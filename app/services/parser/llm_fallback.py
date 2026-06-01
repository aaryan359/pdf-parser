from __future__ import annotations

import json
import os
import re
from typing import Any
from difflib import SequenceMatcher

from groq import Groq

from app.services.parser.constants import STANDARD_UNITS
from app.services.parser.ocr_cleanup import cleanup_ocr_text
from app.services.parser.synonyms import SYNONYMS

DEFAULT_GROQ_MODEL = "openai/gpt-oss-120b"
_MAX_CONTEXT_CHARS = 14000
_MAX_CANDIDATE_LINES = 16
_STACKED_WINDOW_AFTER = 5

_HINTS: dict[str, str] = {
    "serum_creatinine": (
        "Look for: Serum Creatinine, S. Creatinine, Sr. Creat, Creat, Creatinine (S). "
        "Unit: mg/dL. Typical value: 0.6-1.3. Not creatinine clearance."
    ),
    "gfr": (
        "Look for: eGFR, GFR, MDRD GFR, CKD-EPI GFR. "
        "Unit: mL/min/1.73m2. Typical value: 60-120."
    ),
    "creatinine_clearance": (
        "Look for: Creatinine Clearance, CrCl, CCR. "
        "Unit: mL/min. Typical value: 50-130. May be absent."
    ),
    "haemoglobin": (
        "Look for: Haemoglobin, Hemoglobin, Hb, HGB. "
        "Unit: g/dL. Typical value: 8-18. Not MCH, MCHC, HbA1c, or Hb concentration rows."
    ),
    "wbc": (
        "Look for: WBC, TLC, Total Leukocyte Count, Leukocytes, White Cell Count. "
        "Unit: 10^3/uL. Convert /cumm, /cmm, /mm3, cells/uL by dividing by 1000."
    ),
    "platelet_count": (
        "Look for: Platelet Count, PLT, Platelets, Thrombocytes. "
        "Unit: 10^3/uL. Convert Lacs or Lakhs by multiplying by 100."
    ),
    "anc": (
        "Prefer: ANC, Absolute Neutrophil Count, Neutrophils (abs), Neutrophil Abs. "
        "Do not return neutrophil percentage. Unit: 10^3/uL. Convert cells/uL, /uL, /cumm, /mm3 by dividing by 1000."
    ),
    "total_bilirubin": (
        "Look for: Total Bilirubin, T. Bilirubin, T.Bili, Bil-T. "
        "Do not return conjugated or direct bilirubin. Unit: mg/dL."
    ),
    "sgpt_alt": (
        "Look for: SGPT, ALT, Alanine Aminotransferase, ALT/SGPT. "
        "Unit: U/L. IU/L and units/L should be normalized to U/L."
    ),
    "serum_albumin": (
        "Look for: Serum Albumin, S. Albumin, Albumin. "
        "Do not return urine albumin, microalbumin, or albumin-creatinine ratio."
    ),
}

_PARAMETER_KEYWORDS: dict[str, tuple[str, ...]] = {
    "serum_creatinine": ("creatinine", "creat"),
    "gfr": ("gfr", "egfr", "ckd-epi", "mdrd"),
    "creatinine_clearance": ("creatinine clearance", "crcl", "cr cl", "ccr"),
    "haemoglobin": ("haemoglobin", "hemoglobin", "hgb", " hb "),
    "wbc": ("wbc", "total wbc", "tlc", "white cell", "leukocyte", "wcc"),
    "platelet_count": ("platelet", "plt", "thrombocyte"),
    "anc": ("anc", "neutrophil abs", "absolute neutrophil", "neutrophils (abs)", "absolute count"),
    "total_bilirubin": ("total bilirubin", "t. bili", "t bilirubin", "bil-t"),
    "sgpt_alt": ("sgpt", "alt", "alanine aminotransferase", "alanine transaminase"),
    "serum_albumin": ("serum albumin", "albumin"),
}


def _extract_json_object(content: str) -> dict[str, Any] | None:
    text = content.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)

    try:
        parsed = json.loads(text)
        return parsed if isinstance(parsed, dict) else None
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", text, re.DOTALL)
        if not match:
            return None
        try:
            parsed = json.loads(match.group(0))
            return parsed if isinstance(parsed, dict) else None
        except json.JSONDecodeError:
            return None


def _contains_any(line: str, needles: tuple[str, ...]) -> bool:
    lower_line = f" {line.lower()} "
    return any(needle in lower_line for needle in needles)


def _candidate_snippets(raw_text: str, parameter: str) -> str:
    lines = [cleanup_ocr_text(line) for line in raw_text.splitlines()]
    keywords = _PARAMETER_KEYWORDS.get(parameter, ())
    patterns = SYNONYMS.get(parameter, [])
    windows: list[str] = []
    seen_windows: set[tuple[int, int]] = set()

    for index, line in enumerate(lines):
        if not line:
            continue
        if any(re.search(pattern, line, re.IGNORECASE) for pattern in patterns) or _contains_any(line, keywords):
            start = max(0, index - 1)
            end = min(len(lines), index + _STACKED_WINDOW_AFTER)
            key = (start, end)
            if key in seen_windows:
                continue
            seen_windows.add(key)
            window_lines = [candidate for candidate in lines[start:end] if candidate]
            if window_lines:
                windows.append(" | ".join(window_lines))
        if len(windows) >= _MAX_CANDIDATE_LINES:
            break

    if not windows:
        return ""
    return "\n".join(windows[:_MAX_CANDIDATE_LINES])


def _focused_report_text(raw_text: str, parameter: str) -> str:
    snippets = _candidate_snippets(raw_text, parameter)
    if snippets:
        return snippets[:_MAX_CONTEXT_CHARS]
    return cleanup_ocr_text(raw_text)[:_MAX_CONTEXT_CHARS]


def _grounded_raw_text(raw_text: str, candidate_text: str | None) -> str | None:
    if not raw_text:
        return None
    candidate = cleanup_ocr_text(raw_text)
    corpus = cleanup_ocr_text(candidate_text or "")
    if candidate in corpus:
        return candidate
    matched_segments = []
    for segment in [part.strip() for part in candidate.split("|") if part.strip()]:
        if segment in corpus:
            matched_segments.append(segment)
    if len(matched_segments) >= 3:
        return " | ".join(matched_segments)
    candidate_lines = [line for line in candidate.splitlines() if line]
    corpus_lines = [line for line in corpus.splitlines() if line]
    best_line: str | None = None
    best_score = 0.0
    for corpus_line in corpus_lines:
        for candidate_line in candidate_lines or [candidate]:
            score = SequenceMatcher(None, candidate_line.lower(), corpus_line.lower()).ratio()
            if score > best_score:
                best_line = corpus_line
                best_score = score
    if best_line and best_score >= 0.72:
        return best_line
    return None


def _value_is_grounded(value: str | None, grounded_text: str | None) -> bool:
    if value is None or grounded_text is None:
        return False
    try:
        target = str(float(value)).rstrip("0").rstrip(".")
    except ValueError:
        target = str(value).strip()
    compact_text = grounded_text.replace(" ", "")
    return target in compact_text or str(value).strip() in grounded_text


class LLMFallbackService:
    """Fill missing parameters using a Groq-hosted model, grounded in candidate evidence."""

    def __init__(self) -> None:
        api_key = os.getenv("GROQ_API_KEY") or os.getenv("GROQ_API")
        self.model = (
            os.getenv("PATHOLOGY_LLM_MODEL")
            or os.getenv("GROQ_MODEL")
            or DEFAULT_GROQ_MODEL
        )
        self._client = Groq(api_key=api_key) if api_key else None

    @property
    def enabled(self) -> bool:
        return self._client is not None

    def _extract_parameter(self, cleaned_text: str, parameter: str) -> dict[str, Any] | None:
        snippets = _candidate_snippets(cleaned_text, parameter)
        focused_report = _focused_report_text(cleaned_text, parameter)
        prompt = f"""You are a strict medical lab report extraction verifier.

Extract exactly one parameter: {parameter}
Standard unit: {STANDARD_UNITS[parameter]}
Hint: {_HINTS.get(parameter, '')}

Rules:
1. Return only valid JSON.
2. Use exactly this shape: {{"value": "<number as string>", "unit": "<unit>", "raw_text": "<exact evidence line or stacked row>"}}.
3. If the parameter is absent, return {{"value": null, "unit": null, "raw_text": null}}.
4. Use only evidence from the candidate lines or focused report text below.
5. Do not infer, estimate, or calculate missing values.
6. For ANC, return the absolute neutrophil value, not the neutrophil percentage.
7. For haemoglobin, do not use MCH, MCHC, Mean Corpuscular Hb, Hb concentration, or HbA1c.
8. For total_bilirubin, do not use direct, conjugated, or unconjugated bilirubin.
9. For serum_albumin, do not use urine albumin, microalbumin, or albumin-creatinine ratio.
10. If the report uses a stacked table like "Name | Unit | Range | Method | Value", return the full stacked row in raw_text.

Candidate lines:
{snippets or 'No direct candidate lines found.'}

Focused report text:
{focused_report}
"""
        try:
            response = self._client.chat.completions.create(
                model=self.model,
                temperature=0,
                response_format={"type": "json_object"},
                messages=[
                    {
                        "role": "system",
                        "content": "You extract one pathology value from lab report text and respond with grounded JSON only.",
                    },
                    {"role": "user", "content": prompt},
                ],
            )
        except Exception as exc:
            print(f"[LLM] Groq API error: {exc}")
            return None

        content = response.choices[0].message.content or ""
        parsed = _extract_json_object(content)
        if not parsed:
            print(f"[LLM] Could not parse JSON response for {parameter}. Raw: {content[:300]}")
            return None
        return parsed

    def fill_gaps(
        self,
        raw_text: str,
        missing_parameters: list[str],
    ) -> dict[str, dict[str, Any]]:
        if not missing_parameters or not self._client:
            return {}

        cleaned_text = cleanup_ocr_text(raw_text)
        validated: dict[str, dict[str, Any]] = {}
        for parameter in missing_parameters:
            entry = self._extract_parameter(cleaned_text, parameter)
            if not isinstance(entry, dict):
                continue

            value = entry.get("value")
            unit = entry.get("unit")
            raw_line = entry.get("raw_text")
            if value is None or raw_line is None:
                validated[parameter] = {
                    "value": None,
                    "unit": None,
                    "raw_text": None,
                    "source": "llm",
                }
                continue

            grounded_line = _grounded_raw_text(raw_line, cleaned_text)
            if grounded_line is None:
                continue
            if not _value_is_grounded(value, grounded_line):
                continue

            validated[parameter] = {
                "value": str(value).strip(),
                "unit": str(unit).strip() if unit is not None else None,
                "raw_text": grounded_line,
                "source": "llm",
            }

        return validated
