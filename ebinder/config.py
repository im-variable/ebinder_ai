"""Configuration for eBinder AI."""

import os
from pathlib import Path

# Base paths
BASE_DIR = Path(__file__).resolve().parent.parent.parent
DATA_DIR = BASE_DIR / "data"
STORAGE_DIR = DATA_DIR / "documents"
TMF_BASE = DATA_DIR / "tmf"
REDACTED_DIR = DATA_DIR / "redacted"
PENDING_INGEST_DIR = DATA_DIR / "pending_ingest"
DB_PATH = DATA_DIR / "ebinder.db"

# Pagination defaults
DEFAULT_PAGE_SIZE = 50
MAX_PAGE_SIZE = 200

# Ensure directories exist
for d in (DATA_DIR, STORAGE_DIR, TMF_BASE, REDACTED_DIR, PENDING_INGEST_DIR):
    d.mkdir(parents=True, exist_ok=True)

# Document types for classification
DOC_TYPES = ["CV", "Medical_License", "FDA_1572", "Other"]

# TMF taxonomy mapping
TMF_TAXONOMY = {
    "FDA_1572": "01_Regulatory/FDA_1572",
    "CV": "02_Investigator/CV",
    "Medical_License": "02_Investigator/Medical_License",
    "Other": "99_Other",
}
