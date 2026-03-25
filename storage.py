from typing import Optional, Dict
from models import ProcessingJob, ExtractionResult, JobStatus
import uuid


class JobStorage:
    """
    In-memory job storage. Production implementation would use Redis or PostgreSQL.

    This simple implementation is suitable for single-instance deployments
    and development. For distributed systems, replace with Redis (for fast
    in-flight jobs) and PostgreSQL (for historical records).
    """

    def __init__(self):
        self._jobs: Dict[str, ProcessingJob] = {}
        self._results: Dict[str, ExtractionResult] = {}
        self._fingerprint_to_job: Dict[str, str] = {}

    def create_job(self, content_hash: str, fingerprint: str) -> str:
        """
        Create a new processing job.

        Args:
            content_hash: SHA-256 hash of file content
            fingerprint: Deterministic request fingerprint

        Returns:
            Generated job_id
        """
        from datetime import datetime
        from models import ProcessingStage

        job_id = f"doc_{uuid.uuid4().hex[:16]}"

        job = ProcessingJob(
            job_id=job_id,
            status=JobStatus.QUEUED,
            content_hash=content_hash,
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow(),
            progress_percentage=0,
            current_stage=ProcessingStage.INITIAL
        )

        self._jobs[job_id] = job
        self._fingerprint_to_job[fingerprint] = job_id

        return job_id

    def get_job(self, job_id: str) -> Optional[ProcessingJob]:
        """Retrieve job by ID."""
        return self._jobs.get(job_id)

    def get_job_by_fingerprint(self, fingerprint: str) -> Optional[str]:
        """
        Retrieve job_id by content fingerprint for idempotency.

        Returns:
            job_id if fingerprint exists, None otherwise
        """
        return self._fingerprint_to_job.get(fingerprint)

    def update_job_status(
        self,
        job_id: str,
        status: JobStatus,
        progress: int = None,
        stage: str = None
    ) -> None:
        """
        Update job status and progress.

        Args:
            job_id: Job identifier
            status: New status
            progress: Progress percentage (0-100)
            stage: Current processing stage description
        """
        from datetime import datetime
        from models import ProcessingStage

        if job_id not in self._jobs:
            raise ValueError(f"Job {job_id} not found")

        job = self._jobs[job_id]
        job.status = status
        job.updated_at = datetime.utcnow()

        if progress is not None:
            job.progress_percentage = min(100, max(0, progress))

        if stage is not None:
            try:
                job.current_stage = ProcessingStage(stage)
            except ValueError:
                # If not a valid enum, keep current stage
                pass

        self._jobs[job_id] = job

    def store_result(self, result: ExtractionResult) -> None:
        """Store extraction result."""
        self._results[result.job_id] = result

    def get_result(self, job_id: str) -> Optional[ExtractionResult]:
        """Retrieve extraction result."""
        return self._results.get(job_id)

    def job_exists(self, job_id: str) -> bool:
        """Check if job exists."""
        return job_id in self._jobs


# Global storage instance
storage = JobStorage()
