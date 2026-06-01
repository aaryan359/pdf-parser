from __future__ import annotations

ALL_PARAMETERS = [
    "serum_creatinine",
    "gfr",
    "creatinine_clearance",
    "haemoglobin",
    "wbc",
    "platelet_count",
    "anc",
    "total_bilirubin",
    "sgpt_alt",
    "serum_albumin",
]

STANDARD_UNITS: dict[str, str] = {
    "serum_creatinine": "mg/dL",
    "gfr": "mL/min/1.73m2",
    "creatinine_clearance": "mL/min",
    "haemoglobin": "g/dL",
    "wbc": "10^3/uL",
    "platelet_count": "10^3/uL",
    "anc": "10^3/uL",
    "total_bilirubin": "mg/dL",
    "sgpt_alt": "U/L",
    "serum_albumin": "g/dL",
}