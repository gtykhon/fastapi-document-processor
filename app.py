import logging
from fastapi import FastAPI, UploadFile, File, BackgroundTasks, HTTPException
from fastapi.responses import StreamingResponse
from contextlib import asynccontextmanager
from typing import Optional
import json

from models import (
    ProcessingStatus, ExtractionResult, JobStatus, ProcessingStage
)
from storage import storage
from hasher import compute_content_hash, compute_request_fingerprint
from processor import process_document

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """FastAPI lifespan context for startup/shutdown."""
    logger.info("FastAPI Document Processor starting")
    yield
    logger.info("FastAPI Document Processor shutting down")


app = FastAPI(
    title="FastAPI Document Processor",
    description="Production document extraction with content-hash idempotency",
    version="1.0.0",
    lifespan=lifespan
)


@app.post("/documents/")
async def upload_document(
    file: UploadFile = File(...),
    confidence_threshold: float = 0.8,
    enable_ocr: bool = True,
    background_tasks: BackgroundTasks = BackgroundTasks()
) -> dict:
    """
    Upload document for processing.

    Returns job_id immediately. Processing happens asynchronously.
    Check status with GET /documents/{job_id}

    Args:
        file: Document to process (PDF, DOCX, PNG, JPG, TIFF)
        confidence_threshold: Minimum confidence for extracted fields (0.0-1.0)
        enable_ocr: Enable OCR for image-based documents
        background_tasks: FastAPI background task queue

    Returns:
        Job metadata including job_id and content hash for idempotency checks
    """
    # Read file content
    file_bytes = await file.read()

    if not file_bytes:
        raise HTTPException(status_code=400, detail="Empty file")

    logger.info(f"Received document upload: {file.filename} ({len(file_bytes)} bytes)")

    # Compute content hash and request fingerprint
    content_hash = compute_content_hash(file_bytes)
    fingerprint = compute_request_fingerprint(
        content_hash,
        confidence_threshold,
        enable_ocr
    )

    logger.info(f"Content hash: {content_hash[:20]}... Fingerprint: {fingerprint}")

    # Check idempotency: if we've seen this document+options before, return cached job
    existing_job_id = storage.get_job_by_fingerprint(fingerprint)
    if existing_job_id:
        job = storage.get_job(existing_job_id)
        logger.info(f"Fingerprint match found: returning existing job_id {existing_job_id}")
        return {
            "job_id": existing_job_id,
            "status": job.status.value,
            "content_hash": content_hash,
            "created_at": job.created_at.isoformat(),
            "idempotent_match": True
        }

    # Create new processing job
    job_id = storage.create_job(content_hash, fingerprint)
    logger.info(f"Created new job: {job_id}")

    # Queue background processing task
    background_tasks.add_task(
        process_document,
        job_id=job_id,
        file_bytes=file_bytes,
        confidence_threshold=confidence_threshold,
        enable_ocr=enable_ocr
    )

    job = storage.get_job(job_id)
    return {
        "job_id": job_id,
        "status": job.status.value,
        "content_hash": content_hash,
        "created_at": job.created_at.isoformat(),
        "idempotent_match": False
    }


@app.get("/documents/{job_id}")
async def get_status(job_id: str) -> ProcessingStatus:
    """
    Check processing status of a document.

    Returns current status, progress percentage, and processing stage.

    Args:
        job_id: Job identifier returned from upload

    Returns:
        ProcessingStatus with progress and stage information
    """
    job = storage.get_job(job_id)

    if not job:
        raise HTTPException(status_code=404, detail=f"Job {job_id} not found")

    logger.info(f"Status check for {job_id}: {job.status.value} ({job.progress_percentage}%)")

    return ProcessingStatus(
        job_id=job_id,
        status=job.status,
        progress_percentage=job.progress_percentage,
        current_stage=job.current_stage.value,
        created_at=job.created_at,
        updated_at=job.updated_at,
        error_message=None
    )


@app.get("/documents/{job_id}/result")
async def get_result(job_id: str) -> ExtractionResult:
    """
    Get extraction results for a completed document.

    Raises 404 if job not found, 202 if still processing.

    Args:
        job_id: Job identifier returned from upload

    Returns:
        ExtractionResult with extracted fields and metadata
    """
    job = storage.get_job(job_id)

    if not job:
        raise HTTPException(status_code=404, detail=f"Job {job_id} not found")

    if job.status == JobStatus.QUEUED or job.status == JobStatus.PROCESSING:
        raise HTTPException(
            status_code=202,
            detail=f"Job still processing: {job.current_stage.value}"
        )

    if job.status == JobStatus.FAILED:
        raise HTTPException(
            status_code=500,
            detail="Job processing failed"
        )

    result = storage.get_result(job_id)
    if not result:
        raise HTTPException(status_code=500, detail="Result not found")

    logger.info(f"Returning result for {job_id}: {len(result.fields)} fields")
    return result


@app.get("/documents/{job_id}/subscribe")
async def subscribe_to_updates(job_id: str):
    """
    Subscribe to real-time processing updates via Server-Sent Events.

    Client receives status updates as the document progresses through
    processing stages. Connection closes when processing completes.

    Args:
        job_id: Job identifier returned from upload

    Returns:
        EventSourceResponse with streaming updates
    """
    job = storage.get_job(job_id)

    if not job:
        raise HTTPException(status_code=404, detail=f"Job {job_id} not found")

    async def event_generator():
        """Generate SSE events for job progress."""
        last_progress = -1

        while True:
            current_job = storage.get_job(job_id)

            if not current_job:
                yield f"data: {json.dumps({'error': 'Job not found'})}\n\n"
                break

            # Send update if progress changed
            if current_job.progress_percentage != last_progress:
                event = {
                    "job_id": job_id,
                    "status": current_job.status.value,
                    "progress": current_job.progress_percentage,
                    "stage": current_job.current_stage.value,
                    "timestamp": current_job.updated_at.isoformat()
                }
                yield f"data: {json.dumps(event)}\n\n"
                last_progress = current_job.progress_percentage

            # Stop when job completes
            if current_job.status in (JobStatus.COMPLETED, JobStatus.FAILED):
                break

            # Check again in 500ms
            import asyncio
            await asyncio.sleep(0.5)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no"
        }
    )


@app.get("/health")
async def health_check() -> dict:
    """Health check endpoint."""
    return {"status": "healthy", "service": "fastapi-document-processor"}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
