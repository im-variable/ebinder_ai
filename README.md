# eBinder AI — Active Digital Binder Agent

PoC 2: Convert the eBinder into an automated compliance agent with intelligent ingestion, QC, and redaction.

## Setup

```bash
python -m venv .venv
source .venv/bin/activate  # or .venv\Scripts\activate on Windows
pip install -r requirements.txt
```

**Optional (for better OCR on scanned PDFs):**  
Install Tesseract: `brew install tesseract` (macOS) or your system package manager.

## Run

**1. Start the API:**
```bash
export PYTHONPATH="${PYTHONPATH}:$(pwd)/src"
uvicorn ebinder.api:app --reload --port 8000
```

Or use the script: `./run.sh`

**2. Start the UI (in another terminal):**
```bash
streamlit run app_ui.py --server.port 8501
```

**3. Open** http://localhost:8501

## Large batches (100+ documents)

- **Ingest**: Batches of 10+ files run in the background. Returns `job_id`; poll `GET /ingest/jobs/{job_id}`.
- **Documents & Redaction Jobs**: Paginated (`?limit=50&offset=0`). Default page size: 50.
- **Streamlit**: Max upload 500MB. Upload page shows first 20 files; Documents/Jobs pages are paginated.

## API Endpoints

| Method | Path | Description |
|--------|------|-------------|
| POST | `/ingest` | Upload batch (10+ → background job, returns `job_id`) |
| GET | `/ingest/jobs` | List ingest jobs (paginated) |
| GET | `/ingest/jobs/{id}` | Get ingest job status |
| GET | `/documents` | List all documents |
| GET | `/documents/{id}` | Get document detail |
| POST | `/documents/{id}/redact` | Queue redaction (background), returns `job_id` |
| GET | `/redaction/jobs/{job_id}` | Get redaction job status |
| GET | `/redaction/jobs/{job_id}/download` | Download redacted PDF when completed |
| GET | `/tmf` | Get TMF structure |

### Redaction with webhook

Redaction runs in the background. Request with an optional `webhook_url` to be notified on completion:

```bash
curl -X POST "http://localhost:8000/documents/{doc_id}/redact" \
  -H "Content-Type: application/json" \
  -d '{"webhook_url": "https://your-server.com/webhook"}'
# Returns: {"job_id": "...", "status": "pending", "doc_id": "..."}
```

Webhook payload on completion:
```json
{
  "job_id": "...",
  "doc_id": "...",
  "status": "completed",
  "download_url": "http://localhost:8000/redaction/jobs/{job_id}/download"
}
```

On failure:
```json
{"job_id": "...", "doc_id": "...", "status": "failed", "error": "..."}
```

## Capabilities

- **A. Ingestion & Classification:** OCR, auto-classify (CV, License, FDA 1572), TMF filing  
- **B. Quality Control:** Name match, expiry check, signature detection → Approve/Reject/Flag  
- **C. Auto-Redaction:** PHI detection (Presidio/regex), black-out sensitive data in PDFs  

## Project Structure

```
ebinder_ai/
├── src/ebinder/
│   ├── api.py          # FastAPI routes
│   ├── config.py       # Config & TMF taxonomy
│   ├── models.py       # Pydantic models
│   ├── pipeline.py     # Orchestration
│   ├── storage.py      # SQLite + file store
│   └── services/
│       ├── ocr.py      # PyMuPDF + Tesseract
│       ├── classifier.py  # Document type detection
│       ├── qc_engine.py   # QC checks
│       └── redaction.py   # PHI redaction
├── docs/ARCHITECTURE.md
├── app_ui.py           # Streamlit UI
├── requirements.txt
└── README.md
```
