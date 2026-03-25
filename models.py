from enum import Enum
from typing import Optional, Dict, Any
from datetime import datetime
from pydantic import BaseModel, Field


class JobStatus(str, Enum):
    """Processing job status enumeration."""
    QUEUED = "queued"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"


class ProcessingStage(str, Enum):
    """Processing stage descriptions."""
    INITIAL = "Initializing"
    DETECT = "Detecting document type"
    TEXT_EXTRACT = "Extracting text"
    OCR = "Running OCR"
    VALIDATE = "Validating results"
    COMPLETE = "Complete"
    ERROR = "Error"


class DocumentUpload(BaseModel):
    """Request model for document upload."""
    file: bytes
    confidence_threshold: float = Field(default=0.8, ge=0.0, le=1.0)
    enable_ocr: bool = Field(default=True)


class ProcessingJob(BaseModel):
    """Job metadata and status."""
    job_id: str
    status: JobStatus
    content_hash: str
    created_at: datetime
    updated_at: datetime
    progress_percentage: int = Field(default=0, ge=0, le=100)
    current_stage: ProcessingStage = ProcessingStage.INITIAL


class ProcessingStatus(BaseModel):
    """Full status response including job and progress."""
    job_id: str
    status: JobStatus
    progress_percentage: int
    current_stage: str
    created_at: datetime
    updated_at: datetime
    error_message: Optional[str] = None


class ExtractionField(BaseModel):
    """Single extracted field with confidence."""
    name: str
    value: str
    confidence: float = Field(ge=0.0, le=1.0)
    page: Optional[int] = None


class ExtractionResult(BaseModel):
    """Complete extraction result."""
    job_id: str
    status: JobStatus
    fields: list[ExtractionField]
    raw_text: Optional[str] = None
    document_type: str
    processing_time_ms: int
    created_at: datetime
    completed_at: datetime
    metadata: Dict[str, Any] = Field(default_factory=dict)
