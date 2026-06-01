from __future__ import annotations

import json
import threading
import uuid
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from fastapi import BackgroundTasks, FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app.schemas import ParseReportResponse
from app.services.parser.constants import ALL_PARAMETERS
from app.services.parser.pipeline import ReportParserService
from app.services.pdf_text import PDFExtractionError, extract_pdf_text

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))

PARAMETER_LABELS = {
    "serum_creatinine": "Serum Creatinine",
    "gfr": "GFR",
    "creatinine_clearance": "Creatinine Clearance",
    "haemoglobin": "Haemoglobin",
    "wbc": "WBC",
    "platelet_count": "Platelet Count",
    "anc": "ANC",
    "total_bilirubin": "Total Bilirubin",
    "sgpt_alt": "SGPT / ALT",
    "serum_albumin": "Serum Albumin",
}

EMPTY_RESULT = {
    "value": None,
    "unit": None,
    "raw_text": None,
    "source": None,
}

app = FastAPI(
    title="Pathology Report Parser",
    description="Extracts 10 key oncology lab values from pathology PDF reports.",
    version="1.0.0",
)
app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")

_parser = ReportParserService()
_jobs: dict[str, dict[str, Any]] = {}
_jobs_lock = threading.Lock()


def _empty_extracted_values() -> dict[str, dict[str, Any]]:
    return {parameter: dict(EMPTY_RESULT) for parameter in ALL_PARAMETERS}


def _create_job(filename: str | None) -> tuple[str, dict[str, Any]]:
    job_id = str(uuid.uuid4())
    job = {
        "job_id": job_id,
        "status": "queued",
        "filename": filename or "Uploaded report.pdf",
        "stages": ["Waiting to start..."],
        "result": {
            "extracted_values": _empty_extracted_values(),
            "confidence": "low",
            "unrecognised_lines": [],
        },
        "error": None,
    }
    with _jobs_lock:
        _jobs[job_id] = job
    return job_id, job


def _get_job(job_id: str) -> dict[str, Any]:
    with _jobs_lock:
        job = _jobs.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Parse job not found.")
    return job


def _append_stage(job_id: str, message: str) -> None:
    with _jobs_lock:
        job = _jobs.get(job_id)
        if not job:
            return
        stages = job.setdefault("stages", [])
        if not stages or stages[-1] != message:
            stages.append(message)


def _process_job(job_id: str, filename: str, pdf_bytes: bytes) -> None:
    with _jobs_lock:
        if job_id in _jobs:
            _jobs[job_id]["status"] = "processing"
            _jobs[job_id]["filename"] = filename or _jobs[job_id]["filename"]
            _jobs[job_id]["stages"] = ["Queued for extraction..."]

    def log(message: str) -> None:
        _append_stage(job_id, message)

    try:
        log("Extracting text from PDF...")
        raw_text = extract_pdf_text(pdf_bytes, progress_callback=log)
        log("Parsing extracted text...")
        result = _parser.parse_text(raw_text, progress_callback=log)
        with _jobs_lock:
            if job_id in _jobs:
                _jobs[job_id]["result"] = result
                _jobs[job_id]["status"] = "completed"
    except PDFExtractionError as exc:
        with _jobs_lock:
            if job_id in _jobs:
                _jobs[job_id]["status"] = "failed"
                _jobs[job_id]["error"] = str(exc)
        log("PDF extraction failed.")
    except Exception as exc:
        with _jobs_lock:
            if job_id in _jobs:
                _jobs[job_id]["status"] = "failed"
                _jobs[job_id]["error"] = f"Unexpected parsing error: {exc}"
        log("Parsing failed unexpectedly.")


async def _validate_pdf_upload(file: UploadFile) -> tuple[str, bytes]:
    if not file.filename or not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF files are accepted.")

    pdf_bytes = await file.read()
    if not pdf_bytes:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")

    return file.filename, pdf_bytes


def _render_results(request: Request, filename: str, results: dict[str, Any]) -> HTMLResponse:
    return templates.TemplateResponse(
        request,
        "results.html",
        {
            "request": request,
            "filename": filename,
            "results": results,
            "results_json": json.dumps(results, indent=2),
            "parameter_labels": PARAMETER_LABELS,
        },
    )


@app.get("/", response_class=HTMLResponse)
async def home(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(request, "index.html", {"request": request})


@app.post("/parse-report", response_model=ParseReportResponse)
async def parse_report(file: UploadFile = File(...)) -> JSONResponse:
    filename, pdf_bytes = await _validate_pdf_upload(file)
    progress_messages: list[str] = []

    try:
        raw_text = extract_pdf_text(pdf_bytes, progress_callback=progress_messages.append)
    except PDFExtractionError as exc:
        raise HTTPException(status_code=422, detail=str(exc))

    result = _parser.parse_text(raw_text, progress_callback=progress_messages.append)
    return JSONResponse(content=result)


@app.post("/parse-report/jobs")
async def create_parse_job(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
) -> JSONResponse:
    filename, pdf_bytes = await _validate_pdf_upload(file)
    job_id, _ = _create_job(filename)
    background_tasks.add_task(_process_job, job_id, filename, pdf_bytes)
    return JSONResponse(
        {
            "job_id": job_id,
            "status": "queued",
            "stage": "Upload received. Starting extraction...",
        }
    )


@app.get("/parse-report/jobs/{job_id}")
async def get_parse_job(job_id: str) -> JSONResponse:
    job = _get_job(job_id)
    return JSONResponse(
        {
            "job_id": job["job_id"],
            "status": job["status"],
            "filename": job["filename"],
            "stages": job.get("stages", []),
            "error": job.get("error"),
        }
    )


@app.get("/parse-report/results/{job_id}", response_class=HTMLResponse)
async def parse_results(request: Request, job_id: str) -> HTMLResponse:
    job = _get_job(job_id)
    if job["status"] == "failed":
        return templates.TemplateResponse(
            request,
            "index.html",
            {"request": request, "error": job.get("error") or "Parsing failed."},
            status_code=422,
        )
    if job["status"] != "completed":
        return RedirectResponse(url="/", status_code=303)
    return _render_results(request, job["filename"], job["result"])


@app.post("/parse-report/view", response_class=HTMLResponse)
async def parse_report_view(request: Request, file: UploadFile = File(...)) -> HTMLResponse:
    filename, pdf_bytes = await _validate_pdf_upload(file)
    progress_messages: list[str] = []

    try:
        raw_text = extract_pdf_text(pdf_bytes, progress_callback=progress_messages.append)
    except PDFExtractionError as exc:
        return templates.TemplateResponse(
            request,
            "index.html",
            {"request": request, "error": str(exc)},
            status_code=422,
        )

    results = _parser.parse_text(raw_text, progress_callback=progress_messages.append)
    return _render_results(request, filename, results)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
