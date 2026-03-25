import pytest
from hasher import compute_content_hash, compute_request_fingerprint


class TestContentHash:
    """Test content hash computation."""

    def test_same_content_same_hash(self):
        """Same file content should produce same hash."""
        content = b"This is test document content"
        hash1 = compute_content_hash(content)
        hash2 = compute_content_hash(content)
        assert hash1 == hash2

    def test_different_content_different_hash(self):
        """Different content should produce different hashes."""
        hash1 = compute_content_hash(b"Content A")
        hash2 = compute_content_hash(b"Content B")
        assert hash1 != hash2

    def test_hash_format(self):
        """Hash should have sha256_ prefix."""
        content = b"test"
        hash_value = compute_content_hash(content)
        assert hash_value.startswith("sha256_")
        assert len(hash_value) == 7 + 64  # prefix + 64 char hex


class TestRequestFingerprint:
    """Test request fingerprint computation."""

    def test_same_options_same_fingerprint(self):
        """Same content and options should produce same fingerprint."""
        content_hash = "sha256_abc123"
        fp1 = compute_request_fingerprint(content_hash, 0.8, True)
        fp2 = compute_request_fingerprint(content_hash, 0.8, True)
        assert fp1 == fp2

    def test_different_threshold_different_fingerprint(self):
        """Different confidence threshold should produce different fingerprint."""
        content_hash = "sha256_abc123"
        fp1 = compute_request_fingerprint(content_hash, 0.8, True)
        fp2 = compute_request_fingerprint(content_hash, 0.9, True)
        assert fp1 != fp2

    def test_different_ocr_setting_different_fingerprint(self):
        """Different OCR setting should produce different fingerprint."""
        content_hash = "sha256_abc123"
        fp1 = compute_request_fingerprint(content_hash, 0.8, True)
        fp2 = compute_request_fingerprint(content_hash, 0.8, False)
        assert fp1 != fp2

    def test_fingerprint_format(self):
        """Fingerprint should have fp_ prefix."""
        content_hash = "sha256_abc123"
        fingerprint = compute_request_fingerprint(content_hash, 0.8, True)
        assert fingerprint.startswith("fp_")

    def test_idempotency_scenario(self):
        """
        Idempotency test: submitting same document with same options
        should produce same fingerprint (indicating cached result should be used).
        """
        file_bytes = b"Invoice document content"
        hash1 = compute_content_hash(file_bytes)
        hash2 = compute_content_hash(file_bytes)

        # First submission
        fp1 = compute_request_fingerprint(hash1, 0.85, True)

        # Resubmission of same document with same options
        fp2 = compute_request_fingerprint(hash2, 0.85, True)

        assert fp1 == fp2  # Same fingerprint -> return cached result
        assert hash1 == hash2  # Hashes also match

        # But if options change, fingerprint differs
        fp3 = compute_request_fingerprint(hash2, 0.9, True)
        assert fp3 != fp1  # Different options -> needs reprocessing
