"""Storage layer - document store and metadata DB."""

import json
import sqlite3
import uuid
from datetime import datetime
from pathlib import Path

from .config import DB_PATH, STORAGE_DIR, TMF_BASE, REDACTED_DIR
from .models import DocumentType, ExtractedData, QCStatus, QCCheck


def _get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    """Create tables if they don't exist."""
    conn = _get_conn()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS ingest_jobs (
            id TEXT PRIMARY KEY,
            status TEXT DEFAULT 'pending',
            total INTEGER DEFAULT 0,
            processed INTEGER DEFAULT 0,
            failed INTEGER DEFAULT 0,
            document_ids TEXT,
            webhook_url TEXT,
            error TEXT,
            created_at TEXT NOT NULL,
            completed_at TEXT
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS redaction_jobs (
            id TEXT PRIMARY KEY,
            doc_id TEXT NOT NULL,
            status TEXT DEFAULT 'pending',
            webhook_url TEXT,
            redacted_path TEXT,
            error TEXT,
            created_at TEXT NOT NULL,
            completed_at TEXT
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS documents (
            id TEXT PRIMARY KEY,
            filename TEXT NOT NULL,
            file_path TEXT NOT NULL,
            document_type TEXT DEFAULT 'Other',
            qc_status TEXT DEFAULT 'pending',
            tmf_path TEXT,
            extracted_data TEXT,
            qc_checks TEXT,
            created_at TEXT NOT NULL
        )
    """)
    conn.commit()
    conn.close()


def save_document(file_content: bytes, filename: str) -> str:
    """Save raw PDF and return document ID."""
    doc_id = str(uuid.uuid4())
    ext = Path(filename).suffix or ".pdf"
    file_path = STORAGE_DIR / f"{doc_id}{ext}"
    file_path.write_bytes(file_content)
    return doc_id, str(file_path)


def insert_document(doc_id: str, filename: str, file_path: str) -> None:
    conn = _get_conn()
    conn.execute(
        """INSERT INTO documents (id, filename, file_path, created_at)
           VALUES (?, ?, ?, ?)""",
        (doc_id, filename, file_path, datetime.utcnow().isoformat()),
    )
    conn.commit()
    conn.close()


def update_extraction(doc_id: str, extracted: ExtractedData) -> None:
    conn = _get_conn()
    conn.execute(
        """UPDATE documents SET document_type = ?, tmf_path = ?, extracted_data = ?
           WHERE id = ?""",
        (extracted.document_type.value, extracted.tmf_path, extracted.model_dump_json(), doc_id),
    )
    conn.commit()
    conn.close()


def update_qc(doc_id: str, status: QCStatus, qc_checks: QCCheck) -> None:
    conn = _get_conn()
    conn.execute(
        """UPDATE documents SET qc_status = ?, qc_checks = ? WHERE id = ?""",
        (status.value, qc_checks.model_dump_json(), doc_id),
    )
    conn.commit()
    conn.close()


def get_document(doc_id: str) -> dict | None:
    conn = _get_conn()
    row = conn.execute("SELECT * FROM documents WHERE id = ?", (doc_id,)).fetchone()
    conn.close()
    if row is None:
        return None
    return dict(row)


def list_documents(limit: int = 50, offset: int = 0) -> tuple[list[dict], int]:
    conn = _get_conn()
    total = conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0]
    rows = conn.execute(
        """SELECT id, filename, document_type, qc_status, tmf_path, created_at
           FROM documents ORDER BY created_at DESC LIMIT ? OFFSET ?""",
        (limit, offset),
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows], total


def get_tmf_tree(limit_per_folder: int = 100) -> dict:
    """Return TMF structure with documents per folder."""
    docs, _ = list_documents(limit=10000, offset=0)
    tree: dict[str, list] = {}
    for d in docs:
        path = d.get("tmf_path") or "99_Other"
        tree.setdefault(path, []).append(d)
    return tree


def get_file_path(doc_id: str) -> Path | None:
    row = get_document(doc_id)
    return Path(row["file_path"]) if row and row.get("file_path") else None


def save_redacted(doc_id: str, content: bytes) -> Path:
    path = REDACTED_DIR / f"{doc_id}_redacted.pdf"
    path.write_bytes(content)
    return path


# --- Redaction job tracking ---

def create_redaction_job(job_id: str, doc_id: str, webhook_url: str | None = None) -> None:
    conn = _get_conn()
    conn.execute(
        """INSERT INTO redaction_jobs (id, doc_id, status, webhook_url, created_at)
           VALUES (?, ?, 'pending', ?, ?)""",
        (job_id, doc_id, webhook_url, datetime.utcnow().isoformat()),
    )
    conn.commit()
    conn.close()


def update_redaction_job_completed(job_id: str, redacted_path: str) -> None:
    conn = _get_conn()
    conn.execute(
        """UPDATE redaction_jobs SET status = 'completed', redacted_path = ?, completed_at = ?
           WHERE id = ?""",
        (redacted_path, datetime.utcnow().isoformat(), job_id),
    )
    conn.commit()
    conn.close()


def update_redaction_job_failed(job_id: str, error: str) -> None:
    conn = _get_conn()
    conn.execute(
        """UPDATE redaction_jobs SET status = 'failed', error = ?, completed_at = ?
           WHERE id = ?""",
        (error, datetime.utcnow().isoformat(), job_id),
    )
    conn.commit()
    conn.close()


def update_redaction_job_processing(job_id: str) -> None:
    conn = _get_conn()
    conn.execute("UPDATE redaction_jobs SET status = 'processing' WHERE id = ?", (job_id,))
    conn.commit()
    conn.close()


def get_redaction_job(job_id: str) -> dict | None:
    conn = _get_conn()
    row = conn.execute("SELECT * FROM redaction_jobs WHERE id = ?", (job_id,)).fetchone()
    conn.close()
    return dict(row) if row else None


def list_redaction_jobs(limit: int = 50, offset: int = 0) -> tuple[list[dict], int]:
    conn = _get_conn()
    total = conn.execute("SELECT COUNT(*) FROM redaction_jobs").fetchone()[0]
    rows = conn.execute(
        """SELECT id, doc_id, status, created_at, completed_at, error
           FROM redaction_jobs ORDER BY created_at DESC LIMIT ? OFFSET ?""",
        (limit, offset),
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows], total


# --- Ingest job tracking ---

def create_ingest_job(job_id: str, total: int, webhook_url: str | None = None) -> None:
    conn = _get_conn()
    conn.execute(
        """INSERT INTO ingest_jobs (id, status, total, webhook_url, created_at)
           VALUES (?, 'pending', ?, ?, ?)""",
        (job_id, total, webhook_url, datetime.utcnow().isoformat()),
    )
    conn.commit()
    conn.close()


def update_ingest_job_progress(job_id: str, processed: int, failed: int, document_ids: list[str]) -> None:
    conn = _get_conn()
    conn.execute(
        """UPDATE ingest_jobs SET processed = ?, failed = ?, document_ids = ?
           WHERE id = ?""",
        (processed, failed, json.dumps(document_ids), job_id),
    )
    conn.commit()
    conn.close()


def update_ingest_job_completed(job_id: str, processed: int, failed: int, document_ids: list[str]) -> None:
    conn = _get_conn()
    conn.execute(
        """UPDATE ingest_jobs SET status = 'completed', processed = ?, failed = ?, document_ids = ?,
           completed_at = ? WHERE id = ?""",
        (processed, failed, json.dumps(document_ids), datetime.utcnow().isoformat(), job_id),
    )
    conn.commit()
    conn.close()


def update_ingest_job_failed(job_id: str, error: str) -> None:
    conn = _get_conn()
    conn.execute(
        """UPDATE ingest_jobs SET status = 'failed', error = ?, completed_at = ?
           WHERE id = ?""",
        (error, datetime.utcnow().isoformat(), job_id),
    )
    conn.commit()
    conn.close()


def update_ingest_job_processing(job_id: str) -> None:
    conn = _get_conn()
    conn.execute("UPDATE ingest_jobs SET status = 'processing' WHERE id = ?", (job_id,))
    conn.commit()
    conn.close()


def get_ingest_job(job_id: str) -> dict | None:
    conn = _get_conn()
    row = conn.execute("SELECT * FROM ingest_jobs WHERE id = ?", (job_id,)).fetchone()
    conn.close()
    return dict(row) if row else None


def list_ingest_jobs(limit: int = 50, offset: int = 0) -> tuple[list[dict], int]:
    conn = _get_conn()
    total = conn.execute("SELECT COUNT(*) FROM ingest_jobs").fetchone()[0]
    rows = conn.execute(
        """SELECT id, status, total, processed, failed, document_ids, created_at, completed_at, error
           FROM ingest_jobs ORDER BY created_at DESC LIMIT ? OFFSET ?""",
        (limit, offset),
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows], total
