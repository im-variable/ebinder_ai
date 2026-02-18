"""PHI detection and PDF redaction."""

from pathlib import Path

import fitz  # PyMuPDF

try:
    from presidio_analyzer import AnalyzerEngine
    from presidio_anonymizer import AnonymizerEngine
    from presidio_anonymizer.entities import OperatorConfig
    HAS_PRESIDIO = True
except ImportError:
    HAS_PRESIDIO = False

from .ocr import extract_text_pymupdf


def detect_phi_presidio(text: str) -> list[dict]:
    """Use Presidio to detect PHI. Returns list of {entity, start, end, score}."""
    if not HAS_PRESIDIO:
        return _detect_phi_regex(text)
    engine = AnalyzerEngine()
    results = engine.analyze(text=text, language="en")
    return [
        {"entity": r.entity_type, "start": r.start, "end": r.end, "score": r.score}
        for r in results
    ]


def _detect_phi_regex(text: str) -> list[dict]:
    """Fallback: regex for common PHI patterns."""
    import re
    findings = []
    # MRN / ID numbers
    for m in re.finditer(r"\b(\d{6,12})\b", text):
        findings.append({"entity": "MRN", "start": m.start(), "end": m.end(), "score": 0.8})
    # SSN
    for m in re.finditer(r"\b\d{3}-\d{2}-\d{4}\b", text):
        findings.append({"entity": "SSN", "start": m.start(), "end": m.end(), "score": 0.95})
    # DOB patterns
    for m in re.finditer(r"\b(?:DOB|DOB:)\s*(\d{1,2}[/\-]\d{1,2}[/\-]\d{2,4})\b", text, re.I):
        findings.append({"entity": "DATE_TIME", "start": m.start(), "end": m.end(), "score": 0.9})
    return findings


def redact_pdf(pdf_path: Path, phi_findings: list[dict] | None = None) -> bytes:
    """
    Redact PDF by overlaying black rectangles on detected PHI.
    If phi_findings not provided, runs detection on extracted text.
    """
    doc = fitz.open(pdf_path)
    text, _ = extract_text_pymupdf(pdf_path)

    if phi_findings is None:
        phi_findings = detect_phi_presidio(text)

    # Redact by direct text search for each PHI span
    for phi in phi_findings:
        span = text[phi["start"]:phi["end"]]
        if not span.strip():
            continue
        for page in doc:
            instances = page.search_for(span)
            for rect in instances:
                page.draw_rect(rect, color=(0, 0, 0), fill=(0, 0, 0))

    output = doc.write()
    doc.close()
    return output
