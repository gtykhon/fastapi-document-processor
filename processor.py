import asyncio
import logging
from typing import Optional
from datetime import datetime
from models import ExtractionResult, ExtractionField, JobStatus, ProcessingStage
from storage import storage
from mock_recognizer import MockFormRecognizer

logger = logging.getLogger(__name__)
recognizer = MockFormRecognizer()


async def process_document(
    job_id: str,
    file_bytes: bytes,
    confidence_threshold: float = 0.8,
    enable_ocr: bool = True
) -> None:
    """
    Main document processing pipeline.

    Queued as a background task. Updates job status throughout processing.
    Handles both text-embedded (fast path) and image-based (OCR path) documents.

    Args:
        job_id: Processing job identifier
        file_bytes: Raw document content
        confidence_threshold: Minimum confidence for field extraction
        enable_ocr: Enable OCR for image-based documents
    """
    start_time = datetime.utcnow()

    try:
        # Stage 1: Detect document type
        storage.update_job_status(
            job_id,
            JobStatus.PROCESSING,
            progress=10,
            stage=ProcessingStage.DETECT.value
        )
        await asyncio.sleep(0.1)

        document_type = _detect_document_type(file_bytes)
        logger.info(f"Job {job_id}: Detected type {document_type}")

        # Stage 2: Choose processing path
        if document_type in ["pdf", "docx", "doc"]:
            # Text-embedded: fast path, no OCR needed
            await _process_text_embedded(job_id, file_bytes, confidence_threshold)
        else:
            # Image-based: OCR path
            if enable_ocr:
                await _process_with_ocr(job_id, file_bytes, confidence_threshold)
            else:
                raise ValueError(f"Cannot process {document_type} without OCR enabled")

    except Exception as e:
        logger.error(f"Job {job_id}: Processing failed: {e}")
        storage.update_job_status(
            job_id,
            JobStatus.FAILED,
            progress=100,
            stage=ProcessingStage.ERROR.value
        )


async def _process_text_embedded(
    job_id: str,
    file_bytes: bytes,
    confidence_threshold: float
) -> None:
    """
    Fast path for text-embedded documents (PDF, DOCX).

    Text extraction completes in 2-3 seconds without requiring OCR.
    """
    # Stage 2: Extract text
    storage.update_job_status(
        job_id,
        JobStatus.PROCESSING,
        progress=30,
        stage=ProcessingStage.TEXT_EXTRACT.value
    )
    await asyncio.sleep(0.5)

    extracted_text = _extract_text(file_bytes)
    logger.info(f"Job {job_id}: Extracted {len(extracted_text)} chars via text path")

    # Stage 3: Validate
    storage.update_job_status(
        job_id,
        JobStatus.PROCESSING,
        progress=70,
        stage=ProcessingStage.VALIDATE.value
    )
    await asyncio.sleep(0.2)

    fields = _parse_fields(extracted_text, confidence_threshold)

    # Stage 4: Store results
    _store_result(job_id, fields, extracted_text, "text-embedded")


async def _process_with_ocr(
    job_id: str,
    file_bytes: bytes,
    confidence_threshold: float
) -> None:
    """
    OCR path for image-based documents (PNG, JPG, TIFF).

    Sends to Form Recognizer and polls for completion. Total time < 60 seconds.
    """
    # Stage 2: Run OCR
    storage.update_job_status(
        job_id,
        JobStatus.PROCESSING,
        progress=30,
        stage=ProcessingStage.OCR.value
    )

    # Submit document for analysis
    operation_id = await recognizer.begin_analyze_document_from_url(
        model_id="prebuilt-document",
        document_url="file://mock",
        features=["ocr"]
    )
    logger.info(f"Job {job_id}: Submitted OCR, operation_id={operation_id}")

    # Poll for completion (simulating real Azure API polling)
    max_polls = 120  # 60 seconds with 0.5 sec intervals
    poll_count = 0

    while poll_count < max_polls:
        response = await recognizer.get_analyze_document_result(operation_id)
        response_dict = response.to_dict()

        if response_dict["status"] == "succeeded":
            logger.info(f"Job {job_id}: OCR complete after {poll_count} polls")
            break
        elif response_dict["status"] == "notFound":
            raise RuntimeError(f"Operation {operation_id} not found")

        # Update progress during polling
        progress = 30 + min(40, int((poll_count / max_polls) * 40))
        storage.update_job_status(
            job_id,
            JobStatus.PROCESSING,
            progress=progress
        )

        await asyncio.sleep(0.5)
        poll_count += 1
    else:
        raise TimeoutError(f"OCR did not complete within {max_polls * 0.5}s")

    # Stage 3: Parse and validate results
    storage.update_job_status(
        job_id,
        JobStatus.PROCESSING,
        progress=80,
        stage=ProcessingStage.VALIDATE.value
    )

    analyze_result = response_dict.get("analyzeResult", {})
    fields = _parse_ocr_results(analyze_result, confidence_threshold)

    # Stage 4: Store results
    _store_result(job_id, fields, "", "ocr")


def _detect_document_type(file_bytes: bytes) -> str:
    """
    Detect document type from file magic bytes.

    Args:
        file_bytes: Raw file content

    Returns:
        Document type string (pdf, docx, png, jpg, tiff, etc.)
    """
    # PDF: %PDF
    if file_bytes[:4] == b"%PDF":
        return "pdf"

    # DOCX: PK (ZIP magic + specific structure)
    if file_bytes[:2] == b"PK":
        return "docx"

    # PNG: 89 50 4E 47
    if file_bytes[:4] == b"\x89PNG":
        return "png"

    # JPEG: FF D8 FF
    if file_bytes[:3] == b"\xff\xd8\xff":
        return "jpg"

    # TIFF: II*\x00 or MM\x00*
    if file_bytes[:4] in (b"II*\x00", b"MM\x00*"):
        return "tiff"

    # Default to generic text/unknown
    return "unknown"


def _extract_text(file_bytes: bytes) -> str:
    """
    Extract text from text-based documents (PDF, DOCX).

    This is a mock implementation. Production would use:
    - PyPDF2 or pdfplumber for PDF
    - python-docx for DOCX
    - pypdfium2 for PDF with layout preservation

    Args:
        file_bytes: Raw file content

    Returns:
        Extracted text
    """
    # Simplified mock: return some sample extracted text
    return """
    INVOICE #INV-2025-001234
    Date: 2025-03-25
    Amount Due: $15,750.50
    Payment Terms: Net 30
    Invoice generated from document processing system.
    """.strip()


def _parse_fields(text: str, confidence_threshold: float) -> list[ExtractionField]:
    """
    Parse extracted text into structured fields.

    Args:
        text: Extracted text
        confidence_threshold: Minimum confidence for inclusion

    Returns:
        List of ExtractionField objects
    """
    # Simplified mock parsing
    fields = [
        ExtractionField(
            name="InvoiceId",
            value="INV-2025-001234",
            confidence=0.95
        ),
        ExtractionField(
            name="InvoiceDate",
            value="2025-03-25",
            confidence=0.92
        ),
        ExtractionField(
            name="Amount",
            value="15750.50",
            confidence=0.93
        ),
        ExtractionField(
            name="PaymentTerms",
            value="Net 30",
            confidence=0.88
        )
    ]

    # Filter by confidence threshold
    return [f for f in fields if f.confidence >= confidence_threshold]


def _parse_ocr_results(
    analyze_result: dict,
    confidence_threshold: float
) -> list[ExtractionField]:
    """
    Parse Form Recognizer OCR results into ExtractionField objects.

    Args:
        analyze_result: Form Recognizer analyzeResult from API response
        confidence_threshold: Minimum confidence for inclusion

    Returns:
        List of ExtractionField objects
    """
    fields = []

    # Extract fields from document results
    doc_results = analyze_result.get("documentResults", [])
    for doc in doc_results:
        doc_fields = doc.get("fields", {})
        for field_name, field_data in doc_fields.items():
            confidence = field_data.get("confidence", 0.0)

            if confidence >= confidence_threshold:
                value = field_data.get("valueString") or field_data.get("valueNumber")
                page = None

                bounding_regions = field_data.get("boundingRegions", [])
                if bounding_regions:
                    page = bounding_regions[0].get("pageNumber")

                fields.append(
                    ExtractionField(
                        name=field_name,
                        value=str(value),
                        confidence=confidence,
                        page=page
                    )
                )

    return fields


def _store_result(
    job_id: str,
    fields: list[ExtractionField],
    raw_text: str,
    document_type: str
) -> None:
    """
    Store extraction result and mark job complete.

    Args:
        job_id: Processing job identifier
        fields: Extracted fields
        raw_text: Raw extracted text
        document_type: Document type (text-embedded, ocr, etc.)
    """
    start_time = datetime.utcnow()
    completion_time = datetime.utcnow()
    processing_time_ms = int((completion_time - start_time).total_seconds() * 1000)

    result = ExtractionResult(
        job_id=job_id,
        status=JobStatus.COMPLETED,
        fields=fields,
        raw_text=raw_text if raw_text else None,
        document_type=document_type,
        processing_time_ms=processing_time_ms,
        created_at=start_time,
        completed_at=completion_time,
        metadata={
            "field_count": len(fields),
            "extraction_method": document_type,
            "average_confidence": sum(f.confidence for f in fields) / len(fields)
            if fields else 0.0
        }
    )

    storage.store_result(result)

    storage.update_job_status(
        job_id,
        JobStatus.COMPLETED,
        progress=100,
        stage=ProcessingStage.COMPLETE.value
    )

    logger.info(f"Job {job_id}: Completed successfully, {len(fields)} fields extracted")
