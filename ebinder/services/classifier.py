"""Document type classification (rule-based for PoC)."""

import re
from pathlib import Path

from ..models import DocumentType, ExtractedData
from ..config import TMF_TAXONOMY
from .ocr import extract_text_with_fallback


# Keywords for classification
CV_KEYWORDS = ["curriculum vitae", "education", "experience", "publications", "resume", "board certified"]
LICENSE_KEYWORDS = ["medical license", "physician license", "license number", "expiration", "expires", "renewal", "state medical board"]
FDA_1572_KEYWORDS = ["1572", "statement of investigator", "investigator agreement", "fda form", "clinical trial"]


def classify_document(text: str) -> tuple[DocumentType, float]:
    """Classify document type from extracted text. Returns (type, confidence)."""
    text_lower = text.lower().strip()
    if len(text_lower) < 20:
        return DocumentType.Other, 0.3
    scores = {}
    for kw in CV_KEYWORDS:
        if kw in text_lower:
            scores[DocumentType.CV] = scores.get(DocumentType.CV, 0) + 1
    for kw in LICENSE_KEYWORDS:
        if kw in text_lower:
            scores[DocumentType.Medical_License] = scores.get(DocumentType.Medical_License, 0) + 1
    for kw in FDA_1572_KEYWORDS:
        if kw in text_lower:
            scores[DocumentType.FDA_1572] = scores.get(DocumentType.FDA_1572, 0) + 1
    if not scores:
        return DocumentType.Other, 0.4
    best = max(scores.items(), key=lambda x: x[1])
    confidence = min(0.95, 0.5 + 0.1 * best[1])
    return best[0], confidence


def extract_name(text: str) -> str | None:
    """Simple name extraction - look for 'Name:' or similar pattern."""
    for pattern in [
        r"name[:\s]+([A-Za-z][A-Za-z\s\.\-]+)",
        r"investigator[:\s]+([A-Za-z][A-Za-z\s\.\-]+)",
        r"licensee[:\s]+([A-Za-z][A-Za-z\s\.\-]+)",
    ]:
        m = re.search(pattern, text, re.I)
        if m:
            name = m.group(1).strip()
            if 3 <= len(name) <= 80:
                return name
    return None


def extract_expiry(text: str) -> str | None:
    """Extract license/expiry date."""
    patterns = [
        r"expir(?:ation|es|y)[:\s]+(\d{1,2}[/\-]\d{1,2}[/\-]\d{2,4})",
        r"expir(?:ation|es|y)[:\s]+([A-Za-z]+\s+\d{1,2},?\s+\d{4})",
        r"valid\s+until[:\s]+(\d{1,2}[/\-]\d{1,2}[/\-]\d{2,4})",
        r"(\d{1,2}[/\-]\d{1,2}[/\-]\d{2,4})\s*\(?expir",
    ]
    for pat in patterns:
        m = re.search(pat, text, re.I)
        if m:
            return m.group(1).strip()
    # Generic date near "license" or "expir"
    if "expir" in text.lower() or "license" in text.lower():
        date_match = re.search(r"(\d{1,2}[/\-]\d{1,2}[/\-]\d{2,4})", text)
        if date_match:
            return date_match.group(1)
    return None


def detect_signature(text: str) -> bool:
    """Heuristic: signature block often contains 'signature' or 'signed'."""
    text_lower = text.lower()
    return "signature" in text_lower or "signed" in text_lower or "sign:" in text_lower


def extract_and_classify(pdf_path: Path) -> ExtractedData:
    """Full pipeline: OCR -> classify -> extract entities."""
    text, _ = extract_text_with_fallback(pdf_path)
    doc_type, confidence = classify_document(text)
    tmf_path = TMF_TAXONOMY.get(doc_type.value, TMF_TAXONOMY["Other"])
    return ExtractedData(
        text=text[:5000],  # Cap for storage
        document_type=doc_type,
        confidence=confidence,
        name=extract_name(text),
        expiry_date=extract_expiry(text),
        has_signature=detect_signature(text),
        tmf_path=tmf_path,
    )
