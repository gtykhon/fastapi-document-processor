import hashlib
import json
from typing import Dict, Any


def compute_content_hash(file_bytes: bytes) -> str:
    """
    Compute SHA-256 hash of file contents for idempotency.

    Args:
        file_bytes: Raw file content

    Returns:
        Hexadecimal hash string prefixed with 'sha256_'
    """
    sha256_hash = hashlib.sha256(file_bytes).hexdigest()
    return f"sha256_{sha256_hash}"


def compute_request_fingerprint(
    content_hash: str,
    confidence_threshold: float,
    enable_ocr: bool
) -> str:
    """
    Compute deterministic request fingerprint combining content hash
    and processing options. Same file + same options = same fingerprint.

    This enables idempotent processing: if the same document arrives
    with identical settings, return the cached result instead of
    reprocessing.

    Args:
        content_hash: SHA-256 hash of file contents
        confidence_threshold: Minimum confidence for extracted fields
        enable_ocr: Whether OCR is enabled for this request

    Returns:
        Deterministic fingerprint string
    """
    options = {
        "confidence_threshold": round(confidence_threshold, 3),
        "enable_ocr": enable_ocr
    }

    # Create deterministic string representation
    options_str = json.dumps(options, sort_keys=True, separators=(',', ':'))

    # Combine content hash with options hash
    combined = f"{content_hash}:{options_str}"
    fingerprint_hash = hashlib.sha256(combined.encode()).hexdigest()

    return f"fp_{fingerprint_hash[:16]}"
