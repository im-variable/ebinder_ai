"""FastAPI application."""

import uuid
from pathlib import Path

import httpx
from fastapi import BackgroundTasks, FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse

from .models import RedactRequest
from .pipeline import run_ingest_pipeline, run_redact_pipeline
from .storage import (
    create_redaction_job,
    get_document,
    get_redaction_job,
    get_tmf_tree,
    init_db,
    list_documents,
    list_redaction_jobs,
    update_redaction_job_completed,
    update_redaction_job_failed,
    update_redaction_job_processing,
)

app = FastAPI(title="eBinder AI", description="Active Digital Binder Agent")


@app.on_event("startup")
def startup():
    init_db()


@app.post("/ingest")
async def ingest(files: list[UploadFile] = File(...)):
    """Upload batch of PDFs and run ingest pipeline."""
    ids = []
    for f in files:
        if not f.filename or not f.filename.lower().endswith(".pdf"):
            continue
        content = await f.read()
        doc_id = run_ingest_pipeline(content, f.filename)
        ids.append(doc_id)
    return {"ingested": len(ids), "document_ids": ids}


@app.get("/documents")
async def documents_list():
    """List all documents."""
    return list_documents()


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
async def redaction_jobs_list():
    """List all redaction jobs."""
    return list_redaction_jobs()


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
