from __future__ import annotations

from dataclasses import dataclass


@dataclass(slots=True)
class LineMatch:
    parameter: str
    value: str | None
    unit: str | None
    raw_text: str
    source: str
    score: int
