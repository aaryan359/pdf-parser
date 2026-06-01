# Pathology Report PDF Parser

Hybrid pathology report parsing API built with FastAPI. It accepts a PDF, extracts the 10 required oncology lab values, normalizes units into a fixed schema, and exposes both a REST API and a simple frontend dashboard.

## Features

- `POST /parse-report` accepts a PDF via `multipart/form-data`
- Frontend upload flow at `/` with async job polling and results page
- Hybrid parser:
  - Direct PDF extraction with `pdfplumber` and `PyMuPDF`
  - OCR fallback with Tesseract for scanned or sparse pages
  - Regex + synonym matching for first-pass extraction
  - Groq-hosted LLM fallback for missing or hard-to-read values
  - Deterministic unit normalization on every extracted field
- JSON response includes `extracted_values`, `confidence`, and `unrecognised_lines`

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

Open `http://127.0.0.1:8000`.

## Environment Variables

Create a `.env` file if you want the LLM fallback enabled:

```bash
GROQ_API_KEY=your_groq_key
PATHOLOGY_LLM_MODEL=openai/gpt-oss-120b
```

Notes:

- `PATHOLOGY_LLM_MODEL` is optional. If omitted, the app defaults to `openai/gpt-oss-120b`.
- OCR requires the Tesseract binary to be installed on the machine, not just the Python package.

## API Example

```bash
curl -X POST http://127.0.0.1:8000/parse-report \
  -F "file=@sample_reports/sample_report_indian_lab.pdf"
```


## Notes on Accuracy

- WBC values like `4500 /cumm` are normalized to `4.5 10^3/uL`.
- Platelet values like `1.80 Lacs` are normalized to `180 10^3/uL`.
- ANC values like `2100 cells/uL` are normalized to `2.1 10^3/uL`.
- `IU/L` is normalized to `U/L`.
- `mg/dl` is normalized to `mg/dL`.
- If embedded PDF text is missing or too sparse, the app OCRs the affected pages before parsing.
- When regex coverage is poor, the LLM fallback reviews the full report instead of only a few missing fields.


## Limitations

- Limited to the 10 required parameters only.
- The confidence score reflects extraction completeness, not medical correctness.
- OCR quality still depends on scan sharpness, orientation, and table readability.
- Unknown synonyms or highly unusual layouts can still be missed.
- No clinical interpretation is performed; this is extraction only.
- Regex is formate dependent also.
