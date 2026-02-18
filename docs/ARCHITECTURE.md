# PoC 2: Active Digital Binder Agent — Architecture

This document describes the architecture for converting the eBinder into an automated compliance agent.

---

## High-Level Architecture

```
┌─────────────────────────────────────────────────────────────────────────────────────┐
│                              PRESENTATION LAYER                                       │
├─────────────────────────────────────────────────────────────────────────────────────┤
│  ┌─────────────────────┐  ┌─────────────────────┐  ┌─────────────────────────────┐  │
│  │   Web UI / Client   │  │  Drag-and-Drop      │  │  Document Viewer / Dashboard│  │
│  │   (Streamlit/React) │  │  Batch Upload       │  │  QC Status • Alerts         │  │
│  └──────────┬──────────┘  └──────────┬──────────┘  └──────────────┬──────────────┘  │
└─────────────┼────────────────────────┼─────────────────────────────┼─────────────────┘
              │                        │                             │
              └────────────────────────┼─────────────────────────────┘
                                       │ REST / WebSocket
                                       ▼
┌─────────────────────────────────────────────────────────────────────────────────────┐
│                              API GATEWAY LAYER                                        │
├─────────────────────────────────────────────────────────────────────────────────────┤
│  ┌─────────────────────────────────────────────────────────────────────────────────┐│
│  │                    FastAPI Application                                            ││
│  │  /ingest • /classify • /qc • /redact • /documents • /tmf                         ││
│  └─────────────────────────────────────────────────────────────────────────────────┘│
└─────────────────────────────────────────────┬───────────────────────────────────────┘
                                              │
              ┌───────────────────────────────┼───────────────────────────────┐
              │                               │                               │
              ▼                               ▼                               ▼
┌─────────────────────────────┐ ┌─────────────────────────────┐ ┌─────────────────────────────┐
│   CAPABILITY A              │ │   CAPABILITY B              │ │   CAPABILITY C              │
│   Ingestion & Classification│ │   Quality Control           │ │   Privacy / Redaction       │
├─────────────────────────────┤ ├─────────────────────────────┤ ├─────────────────────────────┤
│ • File Store (S3/local)     │ │ • QC Engine                 │ │ • PHI Detector              │
│ • OCR / IDP Service         │ │ • Name Matcher              │ │ • Redaction Engine          │
│ • Document Classifier       │ │ • Expiry Checker            │ │ • Redacted PDF Generator    │
│ • TMF Router                │ │ • Signature Detector        │ │                             │
└──────────────┬──────────────┘ └──────────────┬──────────────┘ └──────────────┬──────────────┘
               │                               │                               │
               └───────────────────────────────┼───────────────────────────────┘
                                              │
                                              ▼
┌─────────────────────────────────────────────────────────────────────────────────────┐
│                              DATA & ORCHESTRATION LAYER                               │
├─────────────────────────────────────────────────────────────────────────────────────┤
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐  ┌──────────────────────────┐  │
│  │ Document     │  │ Extracted    │  │ TMF          │  │ Job Queue (Celery/       │  │
│  │ Store        │  │ Metadata DB  │  │ Taxonomy     │  │ Redis) – async processing│  │
│  │ (Blob)       │  │ (SQLite/     │  │ (File Tree)  │  │                          │  │
│  │              │  │  Postgres)   │  │              │  │                          │  │
│  └──────────────┘  └──────────────┘  └──────────────┘  └──────────────────────────┘  │
└─────────────────────────────────────────────────────────────────────────────────────┘
```

---

## Component Breakdown

### 1. Presentation Layer

| Component | Role |
|-----------|------|
| **Web client** | Streamlit (quick PoC) or React app |
| **Batch upload** | Drag-and-drop for multiple PDFs |
| **Dashboard** | Document list, QC status, alerts, TMF tree view |

### 2. API Gateway

| Endpoint | Purpose |
|----------|---------|
| `POST /ingest` | Upload batch of PDFs |
| `GET /documents/{id}` | Fetch document metadata + status |
| `POST /documents/{id}/redact` | Generate redacted copy |
| `GET /tmf` | List TMF structure + documents per folder |

### 3. Capability A — Ingestion & Classification

```
┌─────────────┐    ┌─────────────┐    ┌─────────────────┐    ┌─────────────┐
│ Raw PDFs    │───▶│ OCR / IDP   │───▶│ Document        │───▶│ TMF Router  │
│ (batch)     │    │ Extractor   │    │ Classifier      │    │ (taxonomy)  │
└─────────────┘    └─────────────┘    └─────────────────┘    └─────────────┘
                           │                     │
                           │                     │ CV / License / FDA 1572
                           ▼                     ▼
                    ┌─────────────────────────────────────┐
                    │ Structured Output: text, entities,   │
                    │ bounding boxes, confidence           │
                    └─────────────────────────────────────┘
```

### 4. Capability B — Quality Control

```
┌─────────────────────────────────────────────────────────────────┐
│                        QC Engine (Orchestrator)                   │
├─────────────────────────────────────────────────────────────────┤
│                                                                   │
│   ┌─────────────┐  ┌─────────────┐  ┌─────────────────┐         │
│   │ Name        │  │ Expiry      │  │ Signature       │         │
│   │ Matcher     │  │ Checker     │  │ Detector        │         │
│   │ (CV↔License)│  │ (date logic)│  │ (presence check)│         │
│   └──────┬──────┘  └──────┬──────┘  └────────┬────────┘         │
│          │                │                   │                   │
│          └────────────────┼───────────────────┘                   │
│                           ▼                                       │
│                 ┌─────────────────┐                               │
│                 │ QC Decision     │  → Approve / Reject / Flag    │
│                 │ Aggregator      │                               │
│                 └─────────────────┘                               │
└─────────────────────────────────────────────────────────────────┘
```

### 5. Capability C — Privacy / Redaction

```
┌─────────────┐    ┌─────────────────┐    ┌─────────────────────┐
│ Extracted   │───▶│ PHI Detector    │───▶│ Redaction Engine    │
│ Text + BBox │    │ (NER + regex)   │    │ (PDF overlay /      │
│             │    │ Names, MRN, DOB │    │  text removal)      │
└─────────────┘    └─────────────────┘    └──────────┬──────────┘
                                                     │
                                                     ▼
                                            ┌─────────────────┐
                                            │ Redacted PDF    │
                                            │ (sponsor-ready) │
                                            └─────────────────┘
```

---

## End-to-End Data Flow

```
  User                API                  Pipeline                 Data Store
   │                   │                      │                         │
   │  Upload PDFs      │                      │                         │
   │──────────────────▶│                      │                         │
   │                   │  Persist raw         │                         │
   │                   │────────────────────────────────────────────────▶│
   │                   │                      │                         │
   │                   │  Trigger pipeline    │                         │
   │                   │─────────────────────▶│                         │
   │                   │                      │                         │
   │                   │                      │  OCR/IDP                │
   │                   │                      │─────────▶               │
   │                   │                      │  Classify               │
   │                   │                      │─────────▶               │
   │                   │                      │  TMF route              │
   │                   │                      │─────────────────────────▶│
   │                   │                      │  QC checks              │
   │                   │                      │─────────▶               │
   │                   │                      │  Persist metadata       │
   │                   │                      │─────────────────────────▶│
   │                   │                      │                         │
   │                   │◀─────────────────────│  Done                   │
   │  Status + alerts  │                      │                         │
   │◀──────────────────│                      │                         │
   │                   │                      │                         │
   │  Request redact   │                      │                         │
   │──────────────────▶│                      │  PHI detect + redact    │
   │                   │─────────────────────▶│─────────▶               │
   │                   │◀─────────────────────│  Redacted PDF           │
   │  Download PDF     │                      │                         │
   │◀──────────────────│                      │                         │
```

---

## TMF Taxonomy (Logical Structure)

```
Trial Master File (TMF)
├── 01_Regulatory
│   ├── FDA_1572
│   └── Protocol_Approvals
├── 02_Investigator
│   ├── CV
│   ├── Medical_License
│   └── Training_Certificates
├── 03_Site
│   └── ...
└── ...
```

Documents are auto-filed into these buckets based on classification output.

---

## Deployment Patterns

### Option A — Monolith (Recommended for PoC)

```
┌──────────────────────────────────────────┐
│  FastAPI App                              │
│  ├── API routes                           │
│  ├── Ingestion service (in-process)       │
│  ├── QC service (in-process)              │
│  └── Redaction service (in-process)       │
└──────────────────────────────────────────┘
         │
         ├── SQLite / local FS
         └── External: Textract / Doc AI (optional)
```

### Option B — Microservices (For Scale)

```
┌─────────────┐  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐
│ API Gateway │  │ Ingestion   │  │ QC Service  │  │ Redaction   │
│ (FastAPI)   │  │ Service     │  │             │  │ Service     │
└──────┬──────┘  └──────┬──────┘  └──────┬──────┘  └──────┬──────┘
       │                │                │                │
       └────────────────┴────────────────┴────────────────┘
                                    │
                        ┌───────────┴───────────┐
                        │  Message Queue        │
                        │  (Redis / RabbitMQ)   │
                        └───────────┬───────────┘
                                    │
                        ┌───────────┴───────────┐
                        │  Postgres + S3/Blob   │
                        └───────────────────────┘
```

---

## Technology Recommendations

| Layer | Recommendation | Alternative |
|-------|----------------|-------------|
| **API** | FastAPI | Flask |
| **OCR/IDP** | AWS Textract / Google Doc AI | pytesseract + pdf2image |
| **Classification** | LLM (Claude/GPT) | Custom classifier (sklearn) |
| **PHI detection** | Presidio | scrubadub + regex |
| **PDF** | PyMuPDF (fitz) | pypdf |
| **Storage** | SQLite + local FS | Postgres + S3 |
| **Queue** | Redis + Celery (or RQ) | In-process for PoC |
| **Frontend** | Streamlit | React + drag-drop |

---

## Security Considerations

1. **Data at rest** — Encrypt raw PDFs; store in restricted access.
2. **Audit trail** — Log all document access, QC decisions, and redaction events.
3. **PHI handling** — Redaction pipeline runs in isolated step; no PHI in logs or external calls.
4. **Access control** — Role-based access for site vs sponsor views.
