from __future__ import annotations

import re

# Lines that are almost certainly noise (headers, reference range rows, etc.)
_NOISE_PATTERNS = [
    re.compile(r"\breference\s+range\b", re.IGNORECASE),
    re.compile(r"\bnormal\s+range\b", re.IGNORECASE),
    re.compile(r"\bbiological\s+ref", re.IGNORECASE),
    re.compile(r"\bref(?:erence)?\s+interval\b", re.IGNORECASE),
    re.compile(r"\bhba1c\b", re.IGNORECASE),
    re.compile(r"\bha?emoglobin\s+a1c\b", re.IGNORECASE),
    re.compile(r"\bhb\s*a1c\b", re.IGNORECASE),
    re.compile(r"\bhb\s*a2\b", re.IGNORECASE),
    re.compile(r"\bhb\s*f\b", re.IGNORECASE),
    re.compile(r"\bfoetal\s+hb\b", re.IGNORECASE),
    re.compile(r"\bmicroalbumin\b", re.IGNORECASE),
    re.compile(r"\balbumin\s*[:\-]?\s*creatinine\s+ratio\b", re.IGNORECASE),
    re.compile(r"\balbumin\s*:\s*creatinine\b", re.IGNORECASE),
    re.compile(r"\bmg/g\s+creatinine\b", re.IGNORECASE),
    re.compile(r"\burine\s+albumin\b", re.IGNORECASE),
    re.compile(r"\burinary\s+albumin\b", re.IGNORECASE),
    re.compile(r"\brandom\s+urine\s+specimens?\b", re.IGNORECASE),
    re.compile(r"\bproteinuria\b", re.IGNORECASE),
    re.compile(r"\bspinal\s+fluid\b", re.IGNORECASE),
    re.compile(r"\bcsf\b", re.IGNORECASE),
]

_METHOD_PATTERN = re.compile(
    r"\b(calculated|derived|microscopic|colorimetric|electrical.impedance|"
    r"capillary.photometry|method|note|comments?|remarks?|specimen\s+type)\b",
    re.IGNORECASE,
)
_RESULT_HINT_PATTERN = re.compile(
    r"\b(haemoglobin|hemoglobin|hgb|hb|creatinine|gfr|platelet|plt|wbc|tlc|"
    r"bilirubin|albumin|sgpt|alt|neutrophil|anc)\b",
    re.IGNORECASE,
)

# Symbol normalisation map applied before anything else
_SYMBOL_MAP = [
    ("μ", "u"),
    ("Μ", "M"),
    ("×", "x"),
    ("⋅", "."),
    ("·", "."),
    ("°", "^"),
    ("—", "-"),
    ("–", "-"),
    ("⁄", "/"),
    ("º", "o"),
    ("\x00", " "),
]


def cleanup_ocr_text(text: str) -> str:
    """Clean OCR artifacts line-by-line, preserving document structure."""
    if not text:
        return ""

    for old, new in _SYMBOL_MAP:
        text = text.replace(old, new)

    # Pipe / broken-bar mistaken for lowercase L
    text = re.sub(r"[|¡](?=[a-zA-Z])", "l", text)

    # Decimal commas are common in OCR'd lab values.
    text = re.sub(r"(?<=\d),(?=\d)", ".", text)

    # Fix common OCR unit misreads
    text = re.sub(r"\bfcumm\b", "/cumm", text, flags=re.IGNORECASE)
    text = re.sub(r"\bmagfdl\b", "mg/dL", text, flags=re.IGNORECASE)
    text = re.sub(r"\bmb[lL]/min\b", "mL/min", text, flags=re.IGNORECASE)
    text = re.sub(r"\b[Yy][Ll]\b(?=\s|$)", "U/L", text)  # YL → U/L
    text = re.sub(r"\b([HL])(?=\d)", r"\1 ", text)
    text = re.sub(r"10\s*[\^*]\s*3\s*/\s*mm\s*(?:\n|\s+)\s*(?:\^?\s*3)\b", "10^3/mm3", text, flags=re.IGNORECASE)
    text = re.sub(r"\b10\s*[\^*]\s*3\s*/\s*mm\b", "10^3/mm3", text, flags=re.IGNORECASE)
    text = re.sub(r"\b10\s*[\^*]\s*3\s*/\s*ul\b", "10^3/uL", text, flags=re.IGNORECASE)
    text = re.sub(r"\b[gG]m\s*/\s*d[lL]\b", "g/dL", text)
    text = re.sub(r"\bcells?\s*/\s*cum+m?\b", "cells/cumm", text, flags=re.IGNORECASE)
    text = re.sub(r"\b[fF]u[lL]\b", "/uL", text)
    text = re.sub(r"\[\s*[HLJ]\s*\]", " ", text, flags=re.IGNORECASE)
    text = re.sub(r"\b[HLJ]\b(?=\s*(?:/|%|g/dL|mg/dL|U/L|IU/L|cells|lakhs?|lacs?|10\^3))", " ", text, flags=re.IGNORECASE)

    lines = []
    for line in text.split("\n"):
        # Fix letter-O vs zero in numeric context
        line = re.sub(r"(\d)O([.,\d])", r"\g<1>0\2", line)
        # Collapse excessive whitespace within the line
        line = re.sub(r"[ \t]+", " ", line).strip()
        if line:
            lines.append(line)

    return "\n".join(lines)


def is_noise_line(line: str) -> bool:
    """Return True for lines that should be excluded from extraction."""
    if any(p.search(line) for p in _NOISE_PATTERNS):
        return True
    if _METHOD_PATTERN.search(line):
        if _RESULT_HINT_PATTERN.search(line) and re.search(r"\d", line):
            return False
        return True
    return False


def normalize_unit_string(unit: str) -> str:
    """Lowercase, strip spaces, collapse slashes – for comparison only."""
    if not unit:
        return ""
    u = unit.strip().lower().replace(" ", "").replace("\\", "/")
    u = re.sub(r"/+", "/", u)
    return u
