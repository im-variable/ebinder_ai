"""Quality Control engine - name match, expiry, signature checks."""

from datetime import datetime

from ..models import ExtractedData, QCCheck, QCStatus


def normalize_name(name: str | None) -> str:
    """Normalize name for comparison."""
    if not name:
        return ""
    return "".join(c.lower() for c in name if c.isalnum() or c == " ").strip()


def names_match(name1: str | None, name2: str | None) -> bool | None:
    """Check if two names match (fuzzy). Returns None if either is missing."""
    if not name1 or not name2:
        return None
    n1, n2 = normalize_name(name1), normalize_name(name2)
    if not n1 or not n2:
        return None
    # Simple: one contains the other or they share significant words
    words1 = set(w for w in n1.split() if len(w) > 1)
    words2 = set(w for w in n2.split() if len(w) > 1)
    overlap = words1 & words2
    return len(overlap) >= 1  # At least one significant word in common


def is_date_valid(expiry_str: str | None) -> bool | None:
    """Check if expiry date is in the future. Returns None if no date."""
    if not expiry_str:
        return None
    from dateutil import parser as date_parser
    try:
        dt = date_parser.parse(expiry_str)
        return dt.date() > datetime.utcnow().date()
    except Exception:
        return None


def run_qc(extracted: ExtractedData, cv_extracted: ExtractedData | None = None) -> tuple[QCStatus, QCCheck]:
    """
    Run QC checks. For licenses, optionally compare name with CV.
    Returns (status, checks).
    """
    reasons = []
    name_match = None
    license_valid = None
    signature_present = extracted.has_signature

    # Expiry check (for licenses)
    if extracted.document_type.value == "Medical_License":
        license_valid = is_date_valid(extracted.expiry_date)
        if license_valid is False:
            reasons.append("License expired")
        elif license_valid is None and extracted.expiry_date:
            reasons.append("Could not parse expiry date")
        elif license_valid is None:
            reasons.append("No expiry date found")
        # Name match with CV if available
        if cv_extracted and cv_extracted.name:
            name_match = names_match(extracted.name, cv_extracted.name)
            if name_match is False:
                reasons.append("Name on license does not match CV")
    elif extracted.document_type.value == "CV":
        # CV doesn't need expiry; signature optional
        pass
    elif extracted.document_type.value == "FDA_1572":
        if not signature_present:
            reasons.append("Signature required on FDA 1572")

    # Signature check for documents that require it
    if extracted.document_type.value in ("Medical_License", "FDA_1572") and not signature_present:
        reasons.append("Signature not detected")

    checks = QCCheck(
        name_match=name_match,
        license_valid=license_valid,
        signature_present=signature_present,
        reasons=reasons,
    )

    # Aggregate decision
    if reasons:
        if "License expired" in reasons or "Name on license does not match CV" in reasons:
            status = QCStatus.REJECTED
        else:
            status = QCStatus.FLAGGED
    else:
        status = QCStatus.APPROVED

    return status, checks
