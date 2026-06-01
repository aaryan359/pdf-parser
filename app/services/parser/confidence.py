from __future__ import annotations

from app.services.parser.constants import ALL_PARAMETERS


def score_confidence(extracted: dict) -> str:
    found = sum(
        1 for p in ALL_PARAMETERS
        if extracted.get(p) and extracted[p].get("value") is not None
    )
    llm_found = sum(
        1 for p in ALL_PARAMETERS
        if extracted.get(p) and extracted[p].get("value") is not None and extracted[p].get("source") == "llm"
    )
    ratio = found / len(ALL_PARAMETERS)
    llm_ratio = llm_found / len(ALL_PARAMETERS)
    if ratio >= 0.8:
        if llm_ratio > 0.4:
            return "medium"
        return "high"
    if ratio >= 0.5:
        return "medium"
    return "low"
