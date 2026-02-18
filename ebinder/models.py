"""Data models for eBinder AI."""

from datetime import datetime
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


class DocumentType(str, Enum):
    CV = "CV"
    Medical_License = "Medical_License"
    FDA_1572 = "FDA_1572"
    Other = "Other"


class QCStatus(str, Enum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    FLAGGED = "flagged"


class DocumentCreate(BaseModel):
    filename: str
    content_type: str = "application/pdf"


class ExtractedData(BaseModel):
    text: str = ""
    document_type: DocumentType = DocumentType.Other
    confidence: float = 0.0
    name: Optional[str] = None
    expiry_date: Optional[str] = None
    has_signature: bool = False
    tmf_path: Optional[str] = None


class QCCheck(BaseModel):
    name_match: Optional[bool] = None
    license_valid: Optional[bool] = None
    signature_present: Optional[bool] = None
    reasons: list[str] = Field(default_factory=list)


class DocumentResponse(BaseModel):
    id: str
    filename: str
    document_type: DocumentType
    qc_status: QCStatus
    tmf_path: Optional[str] = None
    created_at: datetime
    qc_checks: Optional[QCCheck] = None


class RedactRequest(BaseModel):
    webhook_url: Optional[str] = None


class IngestRequest(BaseModel):
    webhook_url: Optional[str] = None
