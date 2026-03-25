import pytest
from fastapi.testclient import TestClient
from app import app
from storage import storage
from models import JobStatus
import io


@pytest.fixture
def client():
    """FastAPI test client."""
    return TestClient(app)


@pytest.fixture
def pdf_file():
    """Mock PDF file (magic bytes + content)."""
    content = b"%PDF-1.4\n%Mock PDF content\n"
    return io.BytesIO(content)


@pytest.fixture
def image_file():
    """Mock PNG file (magic bytes + content)."""
    content = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01"
    return io.BytesIO(content)


class TestDocumentUpload:
    """Test document upload endpoint."""

    def test_upload_pdf_success(self, client, pdf_file):
        """Successfully upload a PDF document."""
        response = client.post(
            "/documents/",
            files={"file": ("test.pdf", pdf_file, "application/pdf")}
        )

        assert response.status_code == 200
        data = response.json()

        assert "job_id" in data
        assert data["status"] == "queued"
        assert "content_hash" in data
        assert data["content_hash"].startswith("sha256_")
        assert "created_at" in data
        assert data["idempotent_match"] == False

    def test_upload_image_success(self, client, image_file):
        """Successfully upload a PNG image."""
        response = client.post(
            "/documents/",
            files={"file": ("test.png", image_file, "image/png")}
        )

        assert response.status_code == 200
        data = response.json()

        assert "job_id" in data
        assert data["status"] == "queued"

    def test_upload_empty_file(self, client):
        """Reject empty file upload."""
        empty_file = io.BytesIO(b"")
        response = client.post(
            "/documents/",
            files={"file": ("empty.pdf", empty_file, "application/pdf")}
        )

        assert response.status_code == 400

    def test_upload_with_custom_threshold(self, client, pdf_file):
        """Upload with custom confidence threshold."""
        response = client.post(
            "/documents/",
            files={"file": ("test.pdf", pdf_file, "application/pdf")},
            params={"confidence_threshold": 0.95}
        )

        assert response.status_code == 200

    def test_upload_with_ocr_disabled(self, client, pdf_file):
        """Upload with OCR disabled."""
        response = client.post(
            "/documents/",
            files={"file": ("test.pdf", pdf_file, "application/pdf")},
            params={"enable_ocr": False}
        )

        assert response.status_code == 200


class TestIdempotency:
    """Test content hash idempotency."""

    def test_same_document_returns_same_job_id(self, client):
        """Uploading same document twice returns same job_id."""
        document = b"%PDF-1.4\nTest content"

        # First upload
        response1 = client.post(
            "/documents/",
            files={"file": ("test.pdf", io.BytesIO(document), "application/pdf")},
            params={"confidence_threshold": 0.8, "enable_ocr": True}
        )
        job_id_1 = response1.json()["job_id"]
        hash_1 = response1.json()["content_hash"]

        # Second upload of same file
        response2 = client.post(
            "/documents/",
            files={"file": ("test.pdf", io.BytesIO(document), "application/pdf")},
            params={"confidence_threshold": 0.8, "enable_ocr": True}
        )
        job_id_2 = response2.json()["job_id"]
        hash_2 = response2.json()["content_hash"]

        # Should get same job_id and hash
        assert job_id_1 == job_id_2
        assert hash_1 == hash_2
        assert response2.json()["idempotent_match"] == True

    def test_different_threshold_creates_new_job(self, client):
        """Same document with different threshold creates new job."""
        document = b"%PDF-1.4\nTest content"

        # First upload with threshold 0.8
        response1 = client.post(
            "/documents/",
            files={"file": ("test.pdf", io.BytesIO(document), "application/pdf")},
            params={"confidence_threshold": 0.8}
        )
        job_id_1 = response1.json()["job_id"]

        # Second upload with threshold 0.9
        response2 = client.post(
            "/documents/",
            files={"file": ("test.pdf", io.BytesIO(document), "application/pdf")},
            params={"confidence_threshold": 0.9}
        )
        job_id_2 = response2.json()["job_id"]

        # Should get different job_ids
        assert job_id_1 != job_id_2
        assert response2.json()["idempotent_match"] == False


class TestStatusEndpoint:
    """Test status checking endpoint."""

    def test_get_status_existing_job(self, client, pdf_file):
        """Get status of existing job."""
        # Upload document
        upload_response = client.post(
            "/documents/",
            files={"file": ("test.pdf", pdf_file, "application/pdf")}
        )
        job_id = upload_response.json()["job_id"]

        # Check status
        response = client.get(f"/documents/{job_id}")
        assert response.status_code == 200

        data = response.json()
        assert data["job_id"] == job_id
        assert data["status"] in ["queued", "processing", "completed", "failed"]
        assert "progress_percentage" in data
        assert "current_stage" in data
        assert "created_at" in data
        assert "updated_at" in data

    def test_get_status_nonexistent_job(self, client):
        """Get status of non-existent job returns 404."""
        response = client.get("/documents/nonexistent_job")
        assert response.status_code == 404


class TestResultEndpoint:
    """Test result retrieval endpoint."""

    def test_get_result_processing(self, client, pdf_file):
        """Get result while still processing returns 202."""
        # Upload document
        upload_response = client.post(
            "/documents/",
            files={"file": ("test.pdf", pdf_file, "application/pdf")}
        )
        job_id = upload_response.json()["job_id"]

        # Try to get result (should be processing)
        response = client.get(f"/documents/{job_id}/result")

        # Either 202 (still processing) or 200 (quickly completed in test)
        assert response.status_code in (200, 202)

    def test_get_result_nonexistent_job(self, client):
        """Get result for non-existent job returns 404."""
        response = client.get("/documents/nonexistent_job/result")
        assert response.status_code == 404


class TestHealthCheck:
    """Test health check endpoint."""

    def test_health_check(self, client):
        """Health check endpoint returns success."""
        response = client.get("/health")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "healthy"
        assert "service" in data


class TestSubscribeEndpoint:
    """Test real-time updates via Server-Sent Events."""

    def test_subscribe_nonexistent_job(self, client):
        """Subscribe to non-existent job returns 404."""
        response = client.get("/documents/nonexistent_job/subscribe")
        assert response.status_code == 404

    def test_subscribe_existing_job(self, client, pdf_file):
        """Subscribe to existing job returns streaming response."""
        # Upload document
        upload_response = client.post(
            "/documents/",
            files={"file": ("test.pdf", pdf_file, "application/pdf")}
        )
        job_id = upload_response.json()["job_id"]

        # Subscribe to updates
        response = client.get(f"/documents/{job_id}/subscribe")

        # Should return 200 with streaming response
        assert response.status_code == 200
        assert response.headers["content-type"] == "text/event-stream"


class TestConcurrentUploads:
    """Test handling of concurrent document uploads."""

    def test_multiple_different_documents(self, client):
        """Upload multiple different documents."""
        job_ids = []

        for i in range(3):
            content = f"%PDF-1.4\nDocument {i}".encode()
            response = client.post(
                "/documents/",
                files={"file": (f"doc{i}.pdf", io.BytesIO(content), "application/pdf")}
            )
            assert response.status_code == 200
            job_ids.append(response.json()["job_id"])

        # All job_ids should be unique
        assert len(set(job_ids)) == 3

        # All should be retrievable
        for job_id in job_ids:
            response = client.get(f"/documents/{job_id}")
            assert response.status_code == 200
