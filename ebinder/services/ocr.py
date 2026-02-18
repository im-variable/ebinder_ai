"""OCR / text extraction from PDFs."""

import re
from pathlib import Path

import fitz  # PyMuPDF

# Fallback: try pytesseract for scanned PDFs
try:
    import pytesseract
    from pdf2image import convert_from_path
    HAS_TESSERACT = True
except ImportError:
    HAS_TESSERACT = False


def extract_text_pymupdf(pdf_path: Path) -> tuple[str, list[dict]]:
    """
    Extract text and word bounding boxes using PyMuPDF.
    Returns (full_text, list of {text, bbox, page})
    """
    doc = fitz.open(pdf_path)
    full_text_parts = []
    words_with_bbox = []
    for page_num in range(len(doc)):
        page = doc[page_num]
        text = page.get_text()
        full_text_parts.append(text)
        for block in page.get_text("words"):
            x0, y0, x1, y1, word, *_ = block
            words_with_bbox.append({
                "text": word,
                "bbox": (x0, y0, x1, y1),
                "page": page_num + 1,
            })
    doc.close()
    return "\n".join(full_text_parts), words_with_bbox


def extract_text_with_fallback(pdf_path: Path) -> tuple[str, list[dict]]:
    """Extract text; use OCR if PyMuPDF yields little text (scanned PDF)."""
    text, words = extract_text_pymupdf(pdf_path)
    # If very little text extracted, assume scanned - use OCR if available
    if len(text.strip()) < 50 and HAS_TESSERACT:
        try:
            images = convert_from_path(str(pdf_path))
            ocr_texts = []
            for i, img in enumerate(images):
                ocr_texts.append(pytesseract.image_to_string(img))
            text = "\n".join(ocr_texts)
            # OCR doesn't give bbox easily - use simple word split
            for i, line in enumerate(text.split("\n")):
                for word in re.findall(r"\S+", line):
                    words.append({"text": word, "bbox": (0, 0, 0, 0), "page": i + 1})
        except Exception:
            pass
    return text, words
