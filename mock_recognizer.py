import asyncio
import random
from typing import Optional, List, Dict, Any
from datetime import datetime


class MockFormRecognizerResponse:
    """Mock Azure Form Recognizer API response."""

    def __init__(self, job_id: str, status: str, data: Optional[Dict[str, Any]] = None):
        self.job_id = job_id
        self.status = status
        self.data = data or {}

    def to_dict(self) -> Dict[str, Any]:
        return {
            "jobId": self.job_id,
            "status": self.status,
            "analyzeResult": self.data if self.status == "succeeded" else None
        }


class MockFormRecognizer:
    """
    Mock Azure Form Recognizer client for testing and demos.

    Simulates realistic behavior:
    - Immediate response on document submission
    - Status polling required for completion
    - Variable processing time (100-900ms for text, 5-30sec for OCR)
    - Realistic extraction confidence scores
    - Document type detection
    """

    def __init__(self):
        self._jobs: Dict[str, Dict[str, Any]] = {}

    async def begin_analyze_document_from_url(
        self,
        model_id: str,
        document_url: str,
        **kwargs
    ) -> str:
        """
        Mock async document analysis initiation.

        Args:
            model_id: Model identifier (e.g., "prebuilt-document")
            document_url: URL to document

        Returns:
            Operation ID for polling
        """
        import uuid
        operation_id = f"op_{uuid.uuid4().hex[:12]}"

        # Determine if this would be text or OCR path
        is_ocr = kwargs.get("features", []) == ["ocr"] or \
                 document_url.lower().endswith(('.png', '.jpg', '.jpeg', '.tiff', '.bmp'))

        processing_time = random.uniform(5, 30) if is_ocr else random.uniform(0.1, 0.9)

        self._jobs[operation_id] = {
            "status": "notStarted",
            "start_time": datetime.utcnow().timestamp(),
            "processing_time": processing_time,
            "is_ocr": is_ocr,
            "document_url": document_url
        }

        return operation_id

    async def get_analyze_document_result(self, operation_id: str) -> MockFormRecognizerResponse:
        """
        Mock polling for analysis result.

        Args:
            operation_id: Operation ID from begin_analyze_document_from_url

        Returns:
            MockFormRecognizerResponse with current status
        """
        if operation_id not in self._jobs:
            return MockFormRecognizerResponse(operation_id, "notFound")

        job = self._jobs[operation_id]
        elapsed = datetime.utcnow().timestamp() - job["start_time"]

        # Simulate in-progress then completion
        if elapsed < job["processing_time"]:
            return MockFormRecognizerResponse(operation_id, "running")

        # Mark as completed
        job["status"] = "succeeded"

        # Generate realistic extraction data
        extraction_data = self._generate_extraction_data(job["is_ocr"])

        return MockFormRecognizerResponse(
            operation_id,
            "succeeded",
            extraction_data
        )

    def _generate_extraction_data(self, is_ocr: bool) -> Dict[str, Any]:
        """
        Generate realistic mock extraction results.

        Args:
            is_ocr: Whether this came from OCR path (lower confidence)

        Returns:
            Mock extraction data structure
        """
        base_confidence = 0.92 if not is_ocr else 0.85

        fields = [
            {
                "type": "string",
                "valueString": "Invoice #INV-2025-001234",
                "confidence": base_confidence + random.uniform(-0.05, 0.08),
                "boundingRegions": [{"pageNumber": 1}]
            },
            {
                "type": "number",
                "valueNumber": 15750.50,
                "confidence": base_confidence + random.uniform(-0.05, 0.08),
                "boundingRegions": [{"pageNumber": 1}]
            },
            {
                "type": "string",
                "valueString": "2025-03-25",
                "confidence": base_confidence + random.uniform(-0.05, 0.08),
                "boundingRegions": [{"pageNumber": 1}]
            },
            {
                "type": "string",
                "valueString": "Net 30",
                "confidence": base_confidence + random.uniform(-0.05, 0.08),
                "boundingRegions": [{"pageNumber": 1}]
            }
        ]

        return {
            "pages": [{
                "pageNumber": 1,
                "height": 11,
                "width": 8.5,
                "unit": "inch"
            }],
            "documentResults": [{
                "docType": "invoice",
                "boundingRegions": [{"pageNumber": 1}],
                "fields": {
                    "InvoiceId": fields[0],
                    "Amount": fields[1],
                    "InvoiceDate": fields[2],
                    "PaymentTerms": fields[3]
                }
            }]
        }
