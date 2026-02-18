"""FastAPI application."""

import json
import shutil
import uuid
from pathlib import Path

import httpx
from fastapi import BackgroundTasks, FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse

from .config import DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE, PENDING_INGEST_DIR
from .models import RedactRequest
from .pipeline import run_ingest_pipeline, run_redact_pipeline
from .storage import (
    create_ingest_job,
    create_redaction_job,
    get_document,
    get_ingest_job,
    get_redaction_job,
    get_tmf_tree,
    init_db,
    list_documents,
    list_ingest_jobs,
    list_redaction_jobs,
    update_ingest_job_completed,
    update_ingest_job_failed,
    update_ingest_job_processing,
    update_ingest_job_progress,
    update_redaction_job_completed,
    update_redaction_job_failed,
    update_redaction_job_processing,
)

app = FastAPI(title="eBinder AI", description="Active Digital Binder Agent")


@app.on_event("startup")
def startup():
    init_db()


async def _run_ingest_and_webhook(
    job_id: str,
    base_url: str,
    webhook_url: str | None,
):
    """Background: process pending files, update job, call webhook."""
    update_ingest_job_processing(job_id)
    job_dir = PENDING_INGEST_DIR / job_id
    doc_ids = []
    failed = 0
    try:
        if not job_dir.exists():
            raise ValueError("Pending files not found")
        files = sorted(job_dir.iterdir())
        total = len(files)
        for i, path in enumerate(files):
            try:
                content = path.read_bytes()
                filename = path.name
                if filename.count("_", 1) >= 1:
                    filename = filename.split("_", 1)[1]
                doc_id = run_ingest_pipeline(content, filename)
                doc_ids.append(doc_id)
            except Exception:
                failed += 1
            path.unlink(missing_ok=True)
            if (i + 1) % 10 == 0:
                update_ingest_job_progress(job_id, len(doc_ids), failed, doc_ids)
        update_ingest_job_completed(job_id, len(doc_ids), failed, doc_ids)
        payload = {
            "job_id": job_id,
            "status": "completed",
            "ingested": len(doc_ids),
            "failed": failed,
            "document_ids": doc_ids,
        }
    except Exception as e:
        update_ingest_job_failed(job_id, str(e))
        payload = {"job_id": job_id, "status": "failed", "error": str(e)}
    finally:
        if job_dir.exists():
            shutil.rmtree(job_dir, ignore_errors=True)
    if webhook_url:
        try:
            async with httpx.AsyncClient() as client:
                await client.post(webhook_url, json=payload, timeout=30.0)
        except Exception:
            pass


@app.post("/ingest")
async def ingest(
    background_tasks: BackgroundTasks,
    request: Request,
    files: list[UploadFile] = File(...),
    webhook_url: str | None = Form(None),
):
    """
    Upload batch of PDFs. Runs in background for 10+ files.
    Returns job_id for batches; for small batches returns document_ids directly.
    """
    pdfs = [(await f.read(), f.filename or "document.pdf") for f in files if f.filename and f.filename.lower().endswith(".pdf")]
    if not pdfs:
        return {"ingested": 0, "document_ids": []}

    # Small batch: process inline
    if len(pdfs) < 10:
        ids = []
        for content, filename in pdfs:
            try:
                doc_id = run_ingest_pipeline(content, filename)
                ids.append(doc_id)
            except Exception:
                pass
        return {"ingested": len(ids), "document_ids": ids}

    # Large batch: background job
    job_id = str(uuid.uuid4())
    job_dir = PENDING_INGEST_DIR / job_id
    job_dir.mkdir(parents=True, exist_ok=True)
    for i, (content, filename) in enumerate(pdfs):
        safe_name = filename.replace("/", "_").replace("\\", "_")
        (job_dir / f"{i:05d}_{safe_name}").write_bytes(content)
    create_ingest_job(job_id, len(pdfs), webhook_url)
    base_url = str(request.base_url).rstrip("/")
    background_tasks.add_task(_run_ingest_and_webhook, job_id, base_url, webhook_url)
    return {"job_id": job_id, "status": "pending", "total": len(pdfs)}


@app.get("/ingest/jobs")
async def ingest_jobs_list(
    limit: int = Query(DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE),
    offset: int = Query(0, ge=0),
):
    """List ingest jobs with pagination."""
    jobs, total = list_ingest_jobs(limit=limit, offset=offset)
    return {"items": jobs, "total": total, "limit": limit, "offset": offset}


@app.get("/ingest/jobs/{job_id}")
async def ingest_job_status(job_id: str):
    """Get ingest job status."""
    job = get_ingest_job(job_id)
    if not job:
        raise HTTPException(404, "Job not found")
    doc_ids = []
    if job.get("document_ids"):
        try:
            doc_ids = json.loads(job["document_ids"])
        except (json.JSONDecodeError, TypeError):
            pass
    return {
        "job_id": job_id,
        "status": job["status"],
        "total": job["total"],
        "processed": job.get("processed", 0),
        "failed": job.get("failed", 0),
        "document_ids": doc_ids,
        "created_at": job["created_at"],
        "completed_at": job.get("completed_at"),
        "error": job.get("error"),
    }


@app.get("/documents")
async def documents_list(
    limit: int = Query(DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE),
    offset: int = Query(0, ge=0),
):
    """List documents with pagination."""
    items, total = list_documents(limit=limit, offset=offset)
    return {"items": items, "total": total, "limit": limit, "offset": offset}


@app.get("/documents/{doc_id}")
async def document_detail(doc_id: str):
    """Get document metadata and status."""
    doc = get_document(doc_id)
    if not doc:
        raise HTTPException(404, "Document not found")
    return doc


async def _run_redaction_and_webhook(
    job_id: str,
    doc_id: str,
    webhook_url: str | None,
    base_url: str,
):
    """Background task: run redaction, update job, call webhook on completion."""
    update_redaction_job_processing(job_id)
    try:
        path = run_redact_pipeline(doc_id)
        if not path:
            raise ValueError("Document not found or redaction failed")
        update_redaction_job_completed(job_id, str(path))
        payload = {
            "job_id": job_id,
            "doc_id": doc_id,
            "status": "completed",
            "download_url": f"{base_url}/redaction/jobs/{job_id}/download",
        }
    except Exception as e:
        update_redaction_job_failed(job_id, str(e))
        payload = {
            "job_id": job_id,
            "doc_id": doc_id,
            "status": "failed",
            "error": str(e),
        }
    if webhook_url:
        try:
            async with httpx.AsyncClient() as client:
                await client.post(webhook_url, json=payload, timeout=30.0)
        except Exception:
            pass  # Log but don't fail the job


@app.post("/documents/{doc_id}/redact")
async def redact_document(
    doc_id: str,
    background_tasks: BackgroundTasks,
    request: Request,
    body: RedactRequest | None = None,
):
    """
    Queue redaction job (runs in background).
    Optionally provide webhook_url to be notified on completion.
    Returns job_id immediately. Poll GET /redaction/jobs/{job_id} or use webhook.
    """
    doc = get_document(doc_id)
    if not doc:
        raise HTTPException(404, "Document not found")
    job_id = str(uuid.uuid4())
    webhook_url = body.webhook_url if body else None
    create_redaction_job(job_id, doc_id, webhook_url)
    base_url = str(request.base_url).rstrip("/")
    background_tasks.add_task(_run_redaction_and_webhook, job_id, doc_id, webhook_url, base_url)
    return {"job_id": job_id, "status": "pending", "doc_id": doc_id}


@app.get("/redaction/jobs")
async def redaction_jobs_list(
    limit: int = Query(DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE),
    offset: int = Query(0, ge=0),
):
    """List redaction jobs with pagination."""
    items, total = list_redaction_jobs(limit=limit, offset=offset)
    return {"items": items, "total": total, "limit": limit, "offset": offset}


@app.get("/redaction/jobs/{job_id}")
async def redaction_job_status(job_id: str):
    """Get redaction job status."""
    job = get_redaction_job(job_id)
    if not job:
        raise HTTPException(404, "Job not found")
    return {
        "job_id": job_id,
        "doc_id": job["doc_id"],
        "status": job["status"],
        "created_at": job["created_at"],
        "completed_at": job.get("completed_at"),
        "error": job.get("error"),
    }


@app.get("/redaction/jobs/{job_id}/download")
async def redaction_job_download(job_id: str, request: Request):
    """Download redacted PDF when job is completed."""
    job = get_redaction_job(job_id)
    if not job:
        raise HTTPException(404, "Job not found")
    if job["status"] != "completed":
        raise HTTPException(400, f"Job not ready (status: {job['status']})")
    path = job.get("redacted_path")
    if not path or not Path(path).exists():
        raise HTTPException(404, "Redacted file not found")
    doc_id = job["doc_id"]
    return FileResponse(
        path,
        filename=f"{doc_id}_redacted.pdf",
        media_type="application/pdf",
    )


@app.get("/tmf")
async def tmf():
    """Get TMF structure with documents per folder."""
    return get_tmf_tree()
