from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.services.parser.constants import ALL_PARAMETERS
from app.services.parser.ocr_cleanup import cleanup_ocr_text, is_noise_line
from app.services.parser.synonyms import SYNONYMS

_LOOKAHEAD_LINES = 7
_EXTENDED_LOOKAHEAD = {
    "anc": 30,
    "wbc": 12,
    "platelet_count": 10,
}

_VALUE_UNIT = re.compile(
    r"(?<!\w)"
    r"(?:[HL]\s*)?"
    r"(?P<value>\d+(?:\.\d+)?)\s*"
    r"(?P<unit>"
    r"10[\^*]3\s*/?\s*[uo]?[lL]"
    r"|[xX]10[\^*]3\s*/?\s*[uo]?[lL]"
    r"|10[\^*]3\s*/\s*mm[3³]?"
    r"|[xX]10[\^*]3\s*/\s*mm[3³]?"
    r"|lacs?|lakhs?"
    r"|[mg]g?\s*/\s*d[lL]"
    r"|gm\s*/\s*d[lL]"
    r"|[uU]\s*/\s*[lL]"
    r"|[iI][uU]\s*/\s*[lL]"
    r"|units?\s*/\s*[lL]"
    r"|m[lL]\s*/\s*min(?:\s*/\s*1\.73\s*m[\^2²]?)?"
    r"|/c(?:u\.?\s*)?mm"
    r"|/mm[3³]"
    r"|cells?\s*/\s*[uμ][lL]"
    r"|/[uμ][lL]"
    r")?",
    re.IGNORECASE,
)

_ASSIGNED = re.compile(
    r"[:=]\s*(?:[HL]\s*)?(?P<value>\d+(?:\.\d+)?)\s*(?P<unit>[A-Za-z0-9/^.*\s\-]{1,24})?",
)

_RANGE_ONLY = re.compile(r"^\s*\d+(?:\.\d+)?\s*[-–]\s*\d+(?:\.\d+)?\s*$")
_PURE_NUMBER = re.compile(r"^\s*(?:[HL]\s*)?(\d+(?:\.\d+)?)\s*$")
_UNIT_ONLY = re.compile(
    r"^\s*("
    r"mg/?d[lL]|g/?d[lL]|gm/?d[lL]|[uiUI][uU]?/[lL]|units?/?[lL]?|u/?[lL]|"
    r"/c(?:u\.?\s*)?mm|/mm[3³]|cells?/[uμ]?[lL]|/[uμ][lL]|"
    r"10[\^*]3/?[uo]?[lL]|[xX]10[\^*]3/?[uo]?[lL]|10[\^*]3/mm[3³]?|[xX]10[\^*]3/mm[3³]?|"
    r"ml/min(?:/1\.73m[\^2²]?)?|lacs?|lakhs?"
    r")\s*$",
    re.IGNORECASE,
)
_METHOD_ONLY = re.compile(
    r"^(calculated|derived|microscopic|colorimetric|electrical impedance|"
    r"electrical\.impedance|capillary photometry|chemiluminescence|"
    r"bromocresol|g(o|0)d[- ]?p(o|0)d|azobilirubin|sf cube cell analysis|"
    r"copper tartrate|cationic mordant binding|creatinine amidohydrolase|"
    r"urease|uricase|arsenazo iii|uv with p5p(?:,\s*ifcc)?|ifcc|direct- ise)\b",
    re.IGNORECASE,
)
_HEADER_OR_META = re.compile(
    r"\b(test|result|unit|biological|interval|page \d+ of|passport no|"
    r"registration on|printed on|approved on|sample type|patient information|"
    r"client information|laboratory test report|report authenticity)\b",
    re.IGNORECASE,
)

_PREFERRED_UNIT_HINTS: dict[str, tuple[str, ...]] = {
    "serum_creatinine": ("mg/dl",),
    "gfr": ("ml/min/1.73m", "ml/min"),
    "creatinine_clearance": ("ml/min",),
    "haemoglobin": ("g/dl",),
    "wbc": ("/cumm", "/cmm", "/mm3", "10^3", "10*3", "/ul", "cells/ul"),
    "platelet_count": ("lac", "lakh", "/cumm", "/cmm", "/mm3", "10^3", "10*3", "/ul"),
    "anc": ("/cumm", "/cmm", "/mm3", "10^3", "10*3", "/ul", "cells/ul"),
    "total_bilirubin": ("mg/dl",),
    "sgpt_alt": ("u/l", "iu/l", "units/l"),
    "serum_albumin": ("g/dl",),
}

_KNOWN_UNIT_SEARCH = re.compile(
    r"(10[\^*]3\s*/?\s*[uo]?[lL]|[xX]10[\^*]3\s*/?\s*[uo]?[lL]|10[\^*]3\s*/\s*mm[3³]?|"
    r"[xX]10[\^*]3\s*/\s*mm[3³]?|lacs?|lakhs?|mg\s*/\s*d[lL]|g\s*/\s*d[lL]|gm\s*/\s*d[lL]|"
    r"[iI]?[uU]\s*/\s*[lL]|units?\s*/\s*[lL]|m[lL]\s*/\s*min(?:\s*/\s*1\.73\s*m[\^2²]?)?|"
    r"cells?\s*/\s*c(?:u\.?\s*)?mm|cells?\s*/\s*[uμ]?[lL]|/c(?:u\.?\s*)?mm|/mm[3³]|/[uμ][lL])",
    re.IGNORECASE,
)
_FIRST_NUMBER = re.compile(r"\d+(?:\.\d+)?")
_INLINE_RANGE = re.compile(r"\d+(?:\.\d+)?\s*[-–]\s*\d+(?:\.\d+)?")

_REJECT_CONTEXT_PATTERNS: dict[str, tuple[re.Pattern[str], ...]] = {
    "haemoglobin": (
        re.compile(r"\bm\.?\s*c\.?\s*h\.?\b", re.IGNORECASE),
        re.compile(r"\bm\.?\s*c\.?\s*h\.?\s*c\.?\b", re.IGNORECASE),
        re.compile(r"\bmchc\b", re.IGNORECASE),
        re.compile(r"\bmch\b", re.IGNORECASE),
        re.compile(r"\bmean\s+cell\b", re.IGNORECASE),
        re.compile(r"\bmean\s+corpuscular\b", re.IGNORECASE),
        re.compile(r"\bmean\s+cell\s+ha?emoglobin\b", re.IGNORECASE),
        re.compile(r"\bmean\s+cell\s+hb\b", re.IGNORECASE),
        re.compile(r"\bhb\s*conc\b", re.IGNORECASE),
        re.compile(r"\bha?emoglobin\s+conc\b", re.IGNORECASE),
        re.compile(r"\bha?emoglobin\s+a1c\b", re.IGNORECASE),
        re.compile(r"\bhba1c\b", re.IGNORECASE),
        re.compile(r"\brdw\b", re.IGNORECASE),
        re.compile(r"\brbc\b", re.IGNORECASE),
    ),
}


@dataclass
class _Match:
    value: str
    unit: str | None
    raw_text: str
    score: int = field(default=0)


def _clean_line(line: str) -> str:
    line = cleanup_ocr_text(line)
    return re.sub(r"\s+", " ", line).strip()


def _normalize_unit(unit: str | None) -> str:
    if not unit:
        return ""
    return unit.strip().lower().replace(" ", "")


def _iter_value_candidates(search_text: str) -> list[tuple[str, str | None]]:
    assigned = _ASSIGNED.search(search_text)
    candidates: list[tuple[str, str | None]] = []
    if assigned and assigned.group("value"):
        unit = (assigned.group("unit") or "").strip() or None
        candidates.append((assigned.group("value"), unit))

    for match in _VALUE_UNIT.finditer(search_text):
        value = match.group("value")
        if not value:
            continue
        unit = (match.group("unit") or "").strip() or None
        if unit is None and len(search_text.strip()) > 30:
            continue
        candidates.append((value, unit))
    return candidates


def _extract_first_number_with_any_unit(search_text: str) -> tuple[str | None, str | None]:
    if _METHOD_ONLY.match(search_text.strip()):
        return None, None
    number_match = _FIRST_NUMBER.search(search_text)
    if not number_match:
        return None, None
    unit_match = _KNOWN_UNIT_SEARCH.search(search_text[number_match.end():])
    unit = unit_match.group(0).strip() if unit_match else None
    return number_match.group(0), unit


def _extract_table_style_value(parameter: str, search_text: str) -> tuple[str | None, str | None]:
    compact = re.sub(r"\s+", " ", search_text).strip()
    if not compact:
        return None, None

    if parameter == "platelet_count":
        match = re.search(r"(\d+(?:\.\d+)?)\s+\d+(?:\.\d+)?\s*-\s*\d+(?:\.\d+)?\s+(lakhs?/cumm|lacs?/cumm)", compact, re.IGNORECASE)
        if match:
            return match.group(1), match.group(2)

    if parameter in {"haemoglobin", "wbc", "anc", "platelet_count"}:
        match = re.search(
            r"(\d+(?:\.\d+)?)\s+(?:\d+(?:\.\d+)?\s*-\s*\d+(?:\.\d+)?|\d+\s*-\s*\d+)\s+"
            r"(g/dl|gm/dl|/ul|cells/cumm|cells/ul|10\^3/mm3|10\^3/ul|lakhs?/cumm|lacs?/cumm)",
            compact,
            re.IGNORECASE,
        )
        if match:
            return match.group(1), match.group(2)

    return None, None


def _trim_reference_tail(search_text: str) -> str:
    match = _INLINE_RANGE.search(search_text)
    if not match:
        return search_text
    prefix = search_text[:match.start()].rstrip(" :|-")
    return prefix or search_text


def _build_raw_text(lines: list[str], start_idx: int, end_idx: int) -> str:
    chosen = [lines[idx] for idx in range(start_idx, end_idx + 1) if lines[idx]]
    return " | ".join(chosen)


def _line_looks_like_result_context(line: str, match_start: int) -> bool:
    if len(line) <= 90:
        return True
    if match_start <= 20:
        return True
    if any(token in line for token in (":", "=", "|")):
        return True
    return False


def _is_section_or_meta_line(line: str) -> bool:
    return bool(_HEADER_OR_META.search(line))


def _should_reject_trigger_line(parameter: str, line: str) -> bool:
    return any(pattern.search(line) for pattern in _REJECT_CONTEXT_PATTERNS.get(parameter, ()))


def _score_candidate(
    parameter: str,
    value: str,
    unit: str | None,
    offset: int,
    text: str,
    trigger_line: str,
) -> int:
    score = 90 - offset * 10
    normalized_unit = _normalize_unit(unit)

    if unit:
        score += 10

    preferred = _PREFERRED_UNIT_HINTS.get(parameter, ())
    if normalized_unit and any(hint in normalized_unit for hint in preferred):
        score += 20

    if parameter == "anc":
        if normalized_unit and any(hint in normalized_unit for hint in ("/cumm", "/cmm", "/mm3", "/ul", "10^3", "10*3", "cells/ul")):
            score += 220
        elif unit is None:
            try:
                if float(value) <= 100:
                    score -= 80
            except ValueError:
                pass

    if _ASSIGNED.search(text):
        score += 10

    if "|" in text:
        score += 10

    if len(trigger_line) <= 40:
        score += 30
    elif len(trigger_line) > 100:
        score -= 35

    if trigger_line.lower().strip(" :=") == parameter.replace("_", " "):
        score += 15

    if _RANGE_ONLY.match(text.strip()):
        score -= 50

    if "%" in text and parameter in {"anc", "wbc", "platelet_count"}:
        score -= 20

    if len(text) > 120:
        score -= 20

    stripped = text.strip()
    if _PURE_NUMBER.match(stripped):
        score += 35
    elif unit is None and re.search(r"[A-Za-z]{3,}", stripped):
        score -= 70

    if _METHOD_ONLY.match(stripped):
        score -= 160

    return score


def _find_value(parameter: str, lines: list[str], line_idx: int, after_pos: int) -> _Match | None:
    candidates: list[_Match] = []
    fallback_unit: str | None = None
    trigger_line = lines[line_idx]

    lookahead = _EXTENDED_LOOKAHEAD.get(parameter, _LOOKAHEAD_LINES)

    for offset in range(lookahead + 1):
        idx = line_idx + offset
        if idx >= len(lines):
            break

        line = lines[idx]
        if not line or is_noise_line(line):
            continue

        if offset > 0 and _is_section_or_meta_line(line):
            continue

        src = line[after_pos:] if offset == 0 else line
        src = src.strip()
        if not src:
            continue

        if _METHOD_ONLY.match(src):
            continue

        if offset > 0 and parameter != "anc":
            for other_parameter in ALL_PARAMETERS:
                if other_parameter == parameter:
                    continue
                if any(re.search(pattern, src, re.IGNORECASE) for pattern in SYNONYMS[other_parameter]):
                    break
            else:
                pass
            if any(
                re.search(pattern, src, re.IGNORECASE)
                for other_parameter in ALL_PARAMETERS
                if other_parameter != parameter
                for pattern in SYNONYMS[other_parameter]
            ):
                break

        if _RANGE_ONLY.match(src):
            continue

        if _UNIT_ONLY.match(src):
            fallback_unit = src
            continue

        pure = _PURE_NUMBER.match(src)
        if pure:
            score = _score_candidate(parameter, pure.group(1), fallback_unit, offset, line, trigger_line)
            raw_text = _build_raw_text(lines, line_idx, idx) if offset > 0 else line
            if fallback_unit and offset > 0:
                score += 25
            candidates.append(_Match(pure.group(1), fallback_unit, raw_text, score))
            continue

        candidate_src = _trim_reference_tail(src)
        table_value, table_unit = _extract_table_style_value(parameter, src)
        if table_value is not None:
            value_candidates = [(table_value, table_unit)]
        else:
            value_candidates = _iter_value_candidates(candidate_src)
        if value_candidates and all(unit is None for _, unit in value_candidates):
            loose_value, loose_unit = _extract_first_number_with_any_unit(candidate_src)
            if loose_value is not None:
                value_candidates.append((loose_value, loose_unit))
        if not value_candidates:
            loose_value, loose_unit = _extract_first_number_with_any_unit(candidate_src)
            if loose_value is None:
                continue
            value_candidates = [(loose_value, loose_unit)]

        for value, unit in value_candidates:
            effective_unit = unit or fallback_unit
            score = _score_candidate(parameter, value, effective_unit, offset, line, trigger_line)
            raw_text = _build_raw_text(lines, line_idx, idx) if offset > 0 else line
            candidates.append(_Match(value, effective_unit, raw_text, score))

    if not candidates:
        return None
    return max(candidates, key=lambda candidate: candidate.score)


def _extract_anc_from_differential(lines: list[str]) -> _Match | None:
    allowed_units = {"/cmm", "/cumm", "/mm3", "/ul", "cells/ul", "cells/cumm"}
    for idx, line in enumerate(lines):
        if not re.search(r"\bneutrophils?\b", line, re.IGNORECASE):
            continue

        for probe in range(idx + 1, min(len(lines) - 2, idx + 45)):
            unit_line = lines[probe]
            range_line = lines[probe + 1]
            value_line = lines[probe + 2]
            if not unit_line or not range_line or not value_line:
                continue
            if re.search(r"\b(platelet|morphology|esr|complete blood count)\b", unit_line, re.IGNORECASE):
                break
            if not _UNIT_ONLY.match(unit_line):
                continue
            normalized_unit = _normalize_unit(unit_line)
            if normalized_unit not in allowed_units:
                continue
            if not _RANGE_ONLY.match(range_line):
                continue
            pure = _PURE_NUMBER.match(value_line)
            if not pure:
                continue
            return _Match(
                pure.group(1),
                unit_line,
                _build_raw_text(lines, idx, probe + 2),
                210,
            )
    return None


def regex_extract(text: str) -> tuple[dict[str, dict], list[str]]:
    lines = [_clean_line(line) for line in text.splitlines()]
    best: dict[str, _Match] = {}
    matched_idxs: set[int] = set()

    for idx, line in enumerate(lines):
        if not line or is_noise_line(line) or _is_section_or_meta_line(line):
            continue

        for parameter in ALL_PARAMETERS:
            for pattern in SYNONYMS[parameter]:
                match_obj = re.search(pattern, line, re.IGNORECASE)
                if not match_obj:
                    continue
                if _should_reject_trigger_line(parameter, line):
                    continue
                if not _line_looks_like_result_context(line, match_obj.start()):
                    continue

                match = _find_value(parameter, lines, idx, match_obj.end())
                if not match:
                    continue

                existing = best.get(parameter)
                if existing is None or match.score > existing.score:
                    best[parameter] = match
                    matched_idxs.add(idx)
                break

    if "anc" not in best:
        anc_match = _extract_anc_from_differential(lines)
        if anc_match:
            best["anc"] = anc_match

    results = {
        parameter: {
            "value": match.value,
            "unit": match.unit.strip() if match.unit else None,
            "raw_text": match.raw_text,
            "source": "regex",
        }
        for parameter, match in best.items()
    }

    unrecognised = [
        line
        for idx, line in enumerate(lines)
        if line and idx not in matched_idxs and not is_noise_line(line) and not _is_section_or_meta_line(line)
    ]

    return results, unrecognised
