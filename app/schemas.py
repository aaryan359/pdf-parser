from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class ExtractionResult(BaseModel):
    value: str | None = None
    unit: str | None = None
    raw_text: str | None = None
    source: Literal["regex", "llm"] | None = None


class ParseReportResponse(BaseModel):
    extracted_values: dict[str, ExtractionResult]
    confidence: Literal["high", "medium", "low"]
    unrecognised_lines: list[str] = Field(default_factory=list)
