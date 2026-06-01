from __future__ import annotations

from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from app.services.parser.constants import STANDARD_UNITS
from app.services.parser.ocr_cleanup import normalize_unit_string


def _to_decimal(value: str | None) -> Decimal | None:
    if value is None:
        return None
    try:
        return Decimal(str(value).strip())
    except (InvalidOperation, TypeError):
        return None


def _fmt(d: Decimal) -> str:
    """Format to ≤2 decimal places, stripping trailing zeros."""
    result = d.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP).normalize()
    text = format(result, "f")
    return text.rstrip("0").rstrip(".") if "." in text else text


def _matches(unit: str, *patterns: str) -> bool:
    n = normalize_unit_string(unit)
    for p in patterns:
        if normalize_unit_string(p) in n or n == normalize_unit_string(p):
            return True
    return False


def normalize_units(
    parameter: str,
    value: str | None,
    unit: str | None,
) -> tuple[str | None, str | None]:
    """Return (normalised_value_str, standard_unit) or (None, None)."""
    if value is None:
        return None, None

    num = _to_decimal(value)
    if num is None:
        return value, unit  # can't convert – pass through

    u = unit or ""
    standard = STANDARD_UNITS.get(parameter, unit)

    # ------------------------------------------------------------------
    # WBC  →  10^3/uL
    # /cumm or /cmm: divide by 1000 if > 100
    # ------------------------------------------------------------------
    if parameter == "wbc":
        if _matches(u, "10^3/ul", "x10^3/ul", "10*3/ul", "10^3", "10^3/mm3", "x10^3/mm3"):
            return _fmt(num), standard
        if _matches(u, "/cumm", "/cmm", "/cu mm", "/mm3", "cells/ul", "/ul"):
            return _fmt(num / 1000 if num > 100 else num), standard
        # No unit: heuristic – values > 100 are almost certainly /cumm
        return _fmt(num / 1000 if num > 100 else num), standard

    # ------------------------------------------------------------------
    # Platelet count  →  10^3/uL
    # Lacs: ×100  |  /cumm: ÷1000 if >1000
    # ------------------------------------------------------------------
    if parameter == "platelet_count":
        if _matches(u, "lac", "lakh"):
            return _fmt(num * 100), standard
        if _matches(u, "10^3/ul", "x10^3/ul", "10*3/ul", "10^3", "10^3/mm3", "x10^3/mm3"):
            return _fmt(num), standard
        if _matches(u, "/cumm", "/cmm", "/cu mm", "/mm3", "cells/ul", "/ul"):
            return _fmt(num / 1000 if num > 1000 else num), standard
        return _fmt(num / 1000 if num > 1000 else num), standard

    # ------------------------------------------------------------------
    # ANC  →  10^3/uL
    # cells/uL or /cumm: ÷1000 if > 100
    # ------------------------------------------------------------------
    if parameter == "anc":
        if _matches(u, "10^3/ul", "x10^3/ul", "10*3/ul", "10^3", "10^3/mm3", "x10^3/mm3"):
            return _fmt(num), standard
        if _matches(u, "cells/ul", "/ul", "/cumm", "/cmm", "/cu mm", "/mm3"):
            return _fmt(num / 1000 if num > 100 else num), standard
        return _fmt(num / 1000 if num > 100 else num), standard

    # ------------------------------------------------------------------
    # All other parameters: just normalise the unit label
    # (Numeric value is the same regardless of case/abbreviation)
    # ------------------------------------------------------------------
    return _fmt(num), standard
