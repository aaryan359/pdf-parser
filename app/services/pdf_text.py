"""
PDF text extraction with automatic fallback:
  1. pdfplumber  – best layout-aware text extraction for digital PDFs
  2. PyMuPDF     – second opinion for garbled/encoded fonts
  3. pytesseract – OCR for scanned/image-only pages or full image PDFs
"""
from __future__ import annotations

from collections.abc import Callable
from io import BytesIO

import fitz  # PyMuPDF
import pdfplumber
import pytesseract
from PIL import Image, ImageFilter, ImageOps

PAGE_BREAK = "\f"
MIN_TEXT_LENGTH = 80          
MAX_PRIVATE_USE_RATIO = 0.02  
_OCR_MARKERS = (
    "haemoglobin", "hemoglobin", "creatinine", "albumin", "bilirubin",
    "platelet", "wbc", "tlc", "neutrophil", "sgpt", "alt", "gfr",
    "result", "unit", "range",
)


class PDFExtractionError(ValueError):
    """Raised when a PDF cannot be read by any method."""


def _private_use_ratio(text: str) -> float:
    if not text:
        return 0.0
    count = sum(1 for c in text if 0xE000 <= ord(c) <= 0xF8FF)
    return count / max(len(text), 1)


def _decode_private_use_text(text: str) -> str:
    if not text:
        return ""
    chars: list[str] = []
    for char in text:
        codepoint = ord(char)
        if 0xF000 <= codepoint <= 0xF0FF:
            chars.append(chr(codepoint - 0xF000))
        else:
            chars.append(char)
    return "".join(chars)


def _is_garbled(text: str) -> bool:
    return _private_use_ratio(text) >= MAX_PRIVATE_USE_RATIO


def _join(pages: list[str]) -> str:
    return PAGE_BREAK.join(p.strip() for p in pages if p and p.strip())


def _ocr_score(text: str) -> float:
    if not text:
        return 0.0
    lowered = text.lower()
    marker_hits = sum(1 for marker in _OCR_MARKERS if marker in lowered)
    alnum = sum(1 for char in text if char.isalnum())
    printable = sum(1 for char in text if char.isprintable())
    density = alnum / max(len(text), 1)
    printable_ratio = printable / max(len(text), 1)
    return len(text) + marker_hits * 250 + density * 500 + printable_ratio * 200



def _extract_pdfplumber(pdf_bytes: bytes) -> list[str]:
    """Layout-aware extraction – best for tabular lab reports."""
    with pdfplumber.open(BytesIO(pdf_bytes)) as pdf:
        pages = []
        for page in pdf.pages:
            # Try table extraction first (many lab reports are tables)
            tables = page.extract_tables()
            if tables:
                rows = []
                for table in tables:
                    for row in table:
                        clean = "  ".join(cell or "" for cell in row if cell)
                        if clean.strip():
                            rows.append(clean.strip())
                pages.append(_decode_private_use_text("\n".join(rows)))
            else:
                pages.append(_decode_private_use_text(page.extract_text() or ""))
        return pages


def _extract_pymupdf(pdf_bytes: bytes) -> list[str]:
    """PyMuPDF – good at recovering text from PDFs with custom font encodings."""
    with fitz.open(stream=pdf_bytes, filetype="pdf") as doc:
        return [_decode_private_use_text(page.get_text("text")) for page in doc]


def _prepare_ocr_variants(image: Image.Image) -> list[Image.Image]:
    gray = ImageOps.grayscale(image)
    autocontrast = ImageOps.autocontrast(gray)
    sharpened = autocontrast.filter(ImageFilter.SHARPEN)
    binary = sharpened.point(lambda px: 255 if px > 180 else 0, mode="1").convert("L")
    return [autocontrast, binary]


def _ocr_page_image(image: Image.Image) -> str:
    """Run a fast OCR pass first, then one fallback if needed."""
    variants = _prepare_ocr_variants(image)
    primary = pytesseract.image_to_string(variants[0], config=r"--oem 3 --psm 6 -l eng")
    if _ocr_score(primary) >= 500:
        return primary

    fallback = pytesseract.image_to_string(variants[-1], config=r"--oem 3 --psm 11 -l eng")
    return fallback if _ocr_score(fallback) > _ocr_score(primary) else primary


def _page_to_image(pdf_bytes: bytes, page_index: int, dpi: int = 300) -> Image.Image:
    """Rasterize a single PDF page to a PIL image."""
    with fitz.open(stream=pdf_bytes, filetype="pdf") as doc:
        page = doc[page_index]
        # 300 DPI gives tesseract the best chance with small font lab reports
        matrix = fitz.Matrix(dpi / 72, dpi / 72)
        pix = page.get_pixmap(matrix=matrix, alpha=False)
        return Image.frombytes("RGB", [pix.width, pix.height], pix.samples)


def _ocr_all_pages(pdf_bytes: bytes) -> list[str]:
    """OCR every page – used when direct extraction fails completely."""
    with fitz.open(stream=pdf_bytes, filetype="pdf") as doc:
        results = []
        for i in range(len(doc)):
            img = _page_to_image(pdf_bytes, i, dpi=300)
            results.append(_ocr_page_image(img))
        return results


def _best_direct_extraction(pdf_bytes: bytes) -> list[str]:
    """Try pdfplumber then PyMuPDF; pick whichever gives cleaner text."""
    candidates: list[list[str]] = []
    for extractor in (_extract_pdfplumber, _extract_pymupdf):
        try:
            pages = extractor(pdf_bytes)
            candidates.append(pages)
        except Exception:
            continue

    if not candidates:
        return []

    def score(pages: list[str]) -> float:
        text = _join(pages)
        length = len(text)
        penalty = length * _private_use_ratio(text) * 8
        return length - penalty

    return max(candidates, key=score)


def _needs_ocr(text: str) -> bool:
    return len(text.strip()) < MIN_TEXT_LENGTH or _is_garbled(text)


def _prefer_ocr_over_direct(direct_text: str, ocr_text: str) -> bool:
    if not ocr_text.strip():
        return False
    if not direct_text.strip():
        return True
    return _ocr_score(ocr_text) > _ocr_score(direct_text) * 1.15


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def extract_pdf_text(
    pdf_bytes: bytes,
    progress_callback: Callable[[str], None] | None = None,
) -> str:
    def log(msg: str) -> None:
        if progress_callback:
            progress_callback(msg)

    if not pdf_bytes:
        raise PDFExtractionError("Empty PDF bytes received.")

    log("Attempting direct text extraction...")
    direct_pages = _best_direct_extraction(pdf_bytes)

    # Per-page OCR fallback: fix pages that are sparse or garbled
    if direct_pages:
        log("Checking each page – OCRing sparse/image pages...")
        final_pages: list[str] = []
        for i, page_text in enumerate(direct_pages):
            if _needs_ocr(page_text):
                log(f"  Page {i + 1}: running OCR (image or sparse text detected)...")
                try:
                    img = _page_to_image(pdf_bytes, i, dpi=300)
                    ocr_text = _ocr_page_image(img)
                    if _prefer_ocr_over_direct(page_text, ocr_text):
                        page_text = ocr_text
                except Exception as e:
                    log(f"  Page {i + 1}: OCR failed ({e}), keeping direct extraction.")
            elif _ocr_score(page_text) < 220:
                # Borderline pages can still be scans with weak embedded text.
                try:
                    img = _page_to_image(pdf_bytes, i, dpi=300)
                    ocr_text = _ocr_page_image(img)
                    if _prefer_ocr_over_direct(page_text, ocr_text):
                        log(f"  Page {i + 1}: OCR outperformed weak direct text.")
                        page_text = ocr_text
                except Exception:
                    pass
            final_pages.append(page_text)

        result = _join(final_pages)
        if result.strip():
            return result

    # Full OCR fallback – direct extraction returned nothing at all
    log("Direct extraction empty. Running full OCR on all pages...")
    try:
        ocr_pages = _ocr_all_pages(pdf_bytes)
        result = _join(ocr_pages)
        if result.strip():
            return result
    except Exception as e:
        raise PDFExtractionError(f"Full OCR failed: {e}") from e

    raise PDFExtractionError("Could not extract any text from this PDF.")
