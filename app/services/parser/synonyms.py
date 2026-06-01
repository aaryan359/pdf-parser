from __future__ import annotations

# Each value is a list of regex patterns (case-insensitive) that match the parameter.
# Order matters: more specific patterns first to avoid false matches.
SYNONYMS: dict[str, list[str]] = {
    "serum_creatinine": [
        r"\bserum\s+creatinine\b",
        r"\bcreatinine[,\s]*serum\b",
        r"\bs\.?\s*creatinine\b",
        r"\bsr\.?\s*creat(?:inine)?\b",
        r"\bcreatinine\s*\(s\)\b",
        r"\bcreatinine\s*\(serum\)\b",
        # bare "creatinine" but not "creatinine clearance" or "creatinine ratio"
        r"\bcreat(?:inine)?(?!\s*clear|\s*ratio|\s*cl\b|\s*:\s*creat)",
    ],
    "gfr": [
        r"\be[\s\-]?gfr\b",
        r"\bmdrd\s+gfr\b",
        r"\bmdrd\b",
        r"\bckd[-\s]?epi\b",
        r"\bglomerular\s+filtration\b",
        r"\bgfr\b",
    ],
    "creatinine_clearance": [
        r"\bcreatinine\s+clear(?:ance)?\b",
        r"\bcr\s*cl\b",
        r"\bcrcl\b",
        r"\bccr\b",
        r"\bc\.c\.r\b",
    ],
    "haemoglobin": [
        r"\bha?emoglobin\b",
        r"\bhgb\b",
        # \bHb\b but NOT HbA1c / HbA2 / HbF
        r"\bhb\b(?!\s*a1c|\s*a2|\s*f\b|\s*e\b)",
    ],
    "wbc": [
        r"\bwbc\b",
        r"\bw\.b\.c\.?\b",
        r"\btlc\b",
        r"\btotal\s+leuk[uo]cyte",
        r"\bleuk[uo]cytes?\b",
        r"\bwhite\s+(?:blood\s+)?cells?\b",
        r"\bwhite\s+cell\s+count\b",
        r"\bleucoc",
        r"\bwcc\b",
    ],
    "platelet_count": [
        r"\bplatelet\s*count\b",   
        r"\bplatelet\s+count\b",
        r"\bplatelets?\b",
        r"\bplt\b",
        r"\bplts\b",
        r"\bthrombocytes?\b",
    ],
    "anc": [
        r"\babsolute\s+neutrophil\s+count\b",
        r"\babsolute\s+neutrophil\b",
        r"\bneutrophil\s+abs(?:olute)?\b",
        r"\bneutrophils?\s*\(\s*abs\s*\)",
        r"\bneutrophils?\s*\(\s*absolute\s*\)",
        r"\banc\b",
        r"\ba\.n\.c\.?\b",
        # "Neutrophil Count" only if not preceded by "total"
        r"(?<!total\s)\bneutrophil\s+count\b",
    ],
    "total_bilirubin": [
        r"\btotal\s+bilirubin\b",
        r"\bt\.?\s*bilirubin\b",
        r"\bt\.?\s*bili\b",
        r"\bbil[-\s]?t\b",
        r"\bbilirubin\s+total\b",
        r"\bbilirubin[,\s]*t\b",
    ],
    "sgpt_alt": [
        r"\balt\s*/\s*sgpt\b",
        r"\bsgpt\s*/\s*alt\b",
        r"\bsgpt\b",
        r"\bs\.g\.p\.t\.?\b",
        r"\balanine\s+(?:amino)?transf(?:erase|erases?)?\b",
        r"\balanine\s+transaminase\b",
        r"\balt\b",
        r"\ba\.l\.t\.?\b",
    ],
    "serum_albumin": [
        r"\bserum\s+albumin\b",
        r"\balbumin\s+serum\b",
        r"\bs\.?\s*albumin\b",
        # bare "albumin" but NOT albumin-creatinine ratio / microalbumin / urine albumin
        r"\balbumin(?!\s*[-:]?\s*creatinine|\s*ratio|\s*creat)",
    ],
}
