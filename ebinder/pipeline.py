"""Document processing pipeline orchestration."""

from pathlib import Path

from .models import ExtractedData, QCStatus, QCCheck
from .storage import (
    get_document,
    get_file_path,
    insert_document,
    save_document,
    update_extraction,
    update_qc,
)
from .services.classifier import extract_and_classify
from .services.qc_engine import run_qc
from .config import TMF_BASE


def run_ingest_pipeline(file_content: bytes, filename: str) -> str:
    """
    Full ingest pipeline: save -> OCR -> classify -> TMF route -> QC.
    Returns document ID.
    """
    doc_id, file_path = save_document(file_content, filename)
    insert_document(doc_id, filename, file_path)
    path = Path(file_path)
    extracted = extract_and_classify(path)
    update_extraction(doc_id, extracted)
    status, checks = run_qc(extracted)
    update_qc(doc_id, status, checks)
    return doc_id


def run_ingest_batch(pending_files: list[tuple[bytes, str]]) -> list[str]:
    """Process a batch of (content, filename) tuples. Returns list of doc_ids."""
    doc_ids = []
    for content, filename in pending_files:
        try:
            doc_id = run_ingest_pipeline(content, filename)
            doc_ids.append(doc_id)
        except Exception:
            pass  # Skip failed, continue
    return doc_ids


def run_redact_pipeline(doc_id: str) -> Path | None:
    """Generate redacted PDF for a document. Returns path to redacted file."""
    from .services.redaction import redact_pdf
    from .storage import save_redacted

    path = get_file_path(doc_id)
    if not path or not path.exists():
        return None
    redacted_bytes = redact_pdf(path)
    return save_redacted(doc_id, redacted_bytes)
