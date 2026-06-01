from __future__ import annotations

from collections.abc import Callable

from app.services.parser.confidence import score_confidence
from app.services.parser.constants import ALL_PARAMETERS
from app.services.parser.llm_fallback import LLMFallbackService
from app.services.parser.ocr_cleanup import cleanup_ocr_text
from app.services.parser.regex_engine import regex_extract
from app.services.parser.unit_normalizer import normalize_units

_EMPTY = {"value": None, "unit": None, "raw_text": None, "source": None}

# Pages with fewer than this many synonym hits are skipped when multi-page
_MIN_PAGE_SCORE = 2
_LOW_COVERAGE_THRESHOLD = 4

# Report-section markers for page relevance scoring
_MARKERS = [
    "laboratory", "haemoglobin", "hemoglobin", "bilirubin", "creatinine",
    "platelet", "albumin", "sgpt", "alt", "wbc", "tlc", "anc", "neutrophil",
    "result", "unit", "reference",
]


def _score_page(text: str) -> int:
    t = text.lower()
    return sum(1 for m in _MARKERS if m in t)


def _relevant_text(raw_text: str) -> str:
    """Return only the pages most likely to contain lab values."""
    pages = [p.strip() for p in raw_text.split("\f") if p.strip()]
    if len(pages) <= 1:
        return raw_text
    relevant = [p for p in pages if _score_page(p) >= _MIN_PAGE_SCORE]
    return "\n".join(relevant) if relevant else raw_text


def _has_value(result: dict | None) -> bool:
    return bool(result and result.get("value") is not None)


def _suspicious_regex_match(parameter: str, result: dict | None) -> bool:
    if not result or result.get("source") != "regex" or result.get("value") is None:
        return False

    raw_text = (result.get("raw_text") or "").lower()
    if not raw_text:
        return True

    suspicious_by_parameter = {
        "haemoglobin": ("mch", "mchc", "mean corpuscular", "hb conc", "hba1c", "rbc"),
        "anc": ("%",),
        "total_bilirubin": ("conjugated", "unconjugated", "direct bilirubin"),
        "serum_albumin": ("microalbumin", "urine albumin", "albumin:creatinine", "albumin-creatinine", "ratio"),
        "serum_creatinine": ("clearance", "creatinine ratio"),
    }
    if any(token in raw_text for token in suspicious_by_parameter.get(parameter, ())):
        return True

    value_text = str(result.get("value")).strip()
    compact_raw = raw_text.replace(" ", "")
    if len(raw_text) > 40 and value_text not in compact_raw:
        return True

    return False


def _normalize(parameter: str, raw: dict) -> dict:
    value, unit = normalize_units(parameter, raw.get("value"), raw.get("unit"))
    return {
        "value": value,
        "unit": unit,
        "raw_text": raw.get("raw_text"),
        "source": raw.get("source"),
    }


class ReportParserService:
    """
    Hybrid flow:
      regex → identify missing → LLM for gaps → unit normalisation on everything
    """

    def __init__(self, llm_service: LLMFallbackService | None = None) -> None:
        self.llm = llm_service or LLMFallbackService()

    def parse_text(
        self,
        raw_text: str,
        progress_callback: Callable[[str], None] | None = None,
    ) -> dict:
        def log(msg: str) -> None:
            if progress_callback:
                progress_callback(msg)

        # Step 1 – clean OCR artifacts
        log("Cleaning OCR text...")
        text = cleanup_ocr_text(raw_text)

        # Step 2 – select relevant pages
        log("Selecting relevant pages...")
        text = _relevant_text(text)

        # Step 3 – regex extraction
        log("Running regex extraction...")
        regex_results, unrecognised = regex_extract(text)

        found = sum(1 for p in ALL_PARAMETERS if _has_value(regex_results.get(p)))
        log(f"Regex found {found}/{len(ALL_PARAMETERS)} values.")

        # Step 4 – LLM fills missing or suspicious values, or rescans everything when regex coverage is low
        missing = [p for p in ALL_PARAMETERS if not _has_value(regex_results.get(p))]
        suspicious = [p for p in ALL_PARAMETERS if _suspicious_regex_match(p, regex_results.get(p))]
        llm_targets = list(dict.fromkeys(missing + suspicious))
        if found <= _LOW_COVERAGE_THRESHOLD and self.llm.enabled:
            llm_targets = list(ALL_PARAMETERS)
            log("Regex coverage is low – asking LLM to review the full report.")
        elif suspicious:
            log(f"Regex flagged {len(suspicious)} value(s) for LLM review: {suspicious}")

        llm_results: dict = {}
        if llm_targets and self.llm.enabled:
            log(f"LLM reviewing {len(llm_targets)} parameters.")
            # Send full (cleaned) text so LLM has maximum context
            llm_results = self.llm.fill_gaps(text, llm_targets)
        elif missing:
            log("LLM not configured – skipping fallback.")

        # Step 5 – merge
        # LLM fills gaps and may replace regex hits that were flagged as suspicious.
        merged = dict(regex_results)
        for param in ALL_PARAMETERS:
            llm_val = llm_results.get(param)
            if _has_value(llm_val) and (
                not _has_value(merged.get(param)) or param in suspicious
            ):
                merged[param] = llm_val

        # Step 6 – unit normalisation on every result
        log("Normalising units...")
        extracted = {
            param: _normalize(param, merged.get(param, _EMPTY))
            for param in ALL_PARAMETERS
        }

        log("Done.")
        return {
            "extracted_values": extracted,
            "confidence": score_confidence(extracted),
            "unrecognised_lines": unrecognised[:25],
        }
