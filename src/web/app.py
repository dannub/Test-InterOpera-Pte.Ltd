"""FastAPI — deterministic compliance rule extraction."""

from __future__ import annotations

import json
import shutil
import uuid
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel

from src.env_loader import load_env

load_env()

from src.extraction.engine import extract_rules
from src.extraction.evaluation.holdings_evaluator import evaluate_holdings
from src.extraction.export.excel_export import (
    holdings_to_excel_bytes,
    rules_to_excel_bytes,
    validation_to_excel_bytes,
)
from src.extraction.ingestion.holdings_loader import load_holdings_csv
from src.extraction.library.rule_library import (
    approve_rules_batch,
    import_rules_as_patterns,
    library_stats,
    list_approved_source_documents,
    load_approved_rules,
    load_rule_library,
)

ROOT = Path(__file__).resolve().parent.parent.parent
UPLOAD_DIR = ROOT / "data" / "uploads"
OUTPUT_DIR = ROOT / "output" / "extractions"

app = FastAPI(title="Deterministic Compliance Rule Extraction", version="3.0.0")
templates = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))

static_dir = Path(__file__).parent / "static"
static_dir.mkdir(exist_ok=True)
app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")

_results: dict[str, dict] = {}
_holdings_sessions: dict[str, dict[str, Any]] = {}
_validation_sessions: dict[str, dict[str, Any]] = {}
_library_sessions: dict[str, dict[str, Any]] = {}


def _save_upload(upload: UploadFile, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    with open(dest, "wb") as f:
        shutil.copyfileobj(upload.file, f)


def _store_holdings(session_id: str, data: dict[str, Any]) -> Path:
    out_dir = OUTPUT_DIR / session_id
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "holdings.json").write_text(json.dumps(data, indent=2), encoding="utf-8")
    _holdings_sessions[session_id] = data
    return out_dir


def _import_holdings_file(upload_path: Path, session_id: str) -> dict[str, Any]:
    try:
        data = load_holdings_csv(upload_path)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    _store_holdings(session_id, data)
    return data


def _run_validation(
    session_id: str,
    holdings_data: dict[str, Any],
    *,
    rule_source_mode: str = "extracted",
    extracted_rules: list[dict[str, Any]] | None = None,
    library_document: str | None = None,
    source_document: str | None = None,
) -> dict[str, Any]:
    if rule_source_mode not in ("extracted", "library", "library_file"):
        raise HTTPException(400, "rule_source must be extracted, library, or library_file")

    try:
        validation = evaluate_holdings(
            holdings_data,
            rule_source_mode=rule_source_mode,  # type: ignore[arg-type]
            extracted_rules=extracted_rules,
            library_document=library_document,
            source_document=source_document,
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    out_dir = OUTPUT_DIR / session_id
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "validation.json").write_text(json.dumps(validation, indent=2), encoding="utf-8")
    _validation_sessions[session_id] = validation
    return validation


def _validation_response(session_id: str, validation: dict[str, Any]) -> dict[str, Any]:
    return {
        "validation": validation,
        "validation_download": f"/download/{session_id}/validation.json",
        "validation_excel": f"/download/{session_id}/validation.xlsx",
    }


class ApproveRequest(BaseModel):
    session_id: str
    indices: list[int]
    source_document: str
    approved_by: str = "reviewer"


@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    return templates.TemplateResponse(request, "index.html", {})


@app.get("/library", response_class=HTMLResponse)
async def library_page(request: Request):
    return templates.TemplateResponse(request, "library.html", {})


@app.get("/api/library/rules")
async def api_library_rules(document: str = ""):
    """List approved rules for library browse view."""
    from src.extraction.schema import compute_evaluation_status, map_evaluability

    rules = load_approved_rules()
    if document.strip():
        doc = document.strip().lower()
        rules = [r for r in rules if (r.get("source_document") or "").lower() == doc]

    rows: list[dict[str, Any]] = []
    for rule in sorted(rules, key=lambda r: (r.get("source_document") or "", r.get("source_page") or 0)):
        status = compute_evaluation_status(rule)
        rows.append(
            {
                "rule_name": rule.get("rule_name"),
                "rule_type": rule.get("rule_type"),
                "rule_category": rule.get("rule_category"),
                "source_page": rule.get("source_page"),
                "source_document": rule.get("source_document"),
                "minimum_value": rule.get("minimum_value"),
                "maximum_value": rule.get("maximum_value"),
                "evaluation_status": status,
                "evaluability": map_evaluability(
                    "NOT_EVALUATABLE" if status == "DESCRIPTIVE_ONLY" else status
                ),
            }
        )
    return JSONResponse({"rules": rows, "total": len(rows)})


@app.get("/api/library/stats")
async def api_library_stats():
    stats = library_stats()
    types = load_rule_library()
    return JSONResponse({**stats, "rule_type_list": sorted(types.keys())})


@app.post("/api/library/extract-pdf")
async def api_library_extract_pdf(
    document: UploadFile = File(...),
    scope: str = Form("portfolio"),
):
    if not document.filename:
        raise HTTPException(400, "PDF file is required")
    ext = Path(document.filename).suffix.lower()
    if ext not in (".pdf", ".md", ".txt"):
        raise HTTPException(400, "Document must be .pdf, .md, or .txt")
    if scope not in ("portfolio", "all"):
        raise HTTPException(400, "scope must be portfolio or all")

    session_id = str(uuid.uuid4())[:8]
    upload_path = UPLOAD_DIR / "library" / session_id / Path(document.filename).name
    _save_upload(document, upload_path)

    try:
        result = extract_rules(upload_path, scope=scope)  # type: ignore[arg-type]
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc

    _library_sessions[session_id] = {
        "source_document": document.filename,
        "rules": result["rules"],
        "meta": result.get("meta", {}),
    }

    return JSONResponse(
        {
            "session_id": session_id,
            "source_document": document.filename,
            "rule_count": len(result["rules"]),
            "rules": result["rules"],
            "meta": result.get("meta", {}),
            "gap_analysis": result.get("gap_analysis", {}),
        }
    )


@app.post("/api/library/import-json")
async def api_library_import_json(
    file: UploadFile = File(...),
    approve: str = Form("false"),
    source_document: str = Form(""),
):
    if not file.filename or not file.filename.lower().endswith(".json"):
        raise HTTPException(400, "JSON file is required")

    try:
        data = json.loads((await file.read()).decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise HTTPException(400, f"Invalid JSON: {exc}") from exc

    rules = data.get("rules", [])
    if not isinstance(rules, list) or not rules:
        raise HTTPException(400, "JSON must contain a non-empty 'rules' array")

    doc_name = source_document.strip() or file.filename
    result = import_rules_as_patterns(
        rules,
        source_document=doc_name,
        approve=approve.lower() in ("true", "1", "yes"),
        approved_by="web-import",
    )
    result["stats"] = library_stats()
    return JSONResponse(result)


@app.post("/api/library/approve")
async def api_library_approve(body: ApproveRequest):
    session = _library_sessions.get(body.session_id)
    if not session:
        raise HTTPException(404, "Session not found — re-extract the PDF")
    if not body.indices:
        raise HTTPException(400, "Select at least one rule")

    result = approve_rules_batch(
        session["rules"],
        body.indices,
        source_document=body.source_document or session["source_document"],
        approved_by=body.approved_by,
    )
    result["stats"] = library_stats()
    return JSONResponse(result)


@app.get("/api/library/documents")
async def api_library_documents():
    """Approved rule sets grouped by source document."""
    docs = list_approved_source_documents()
    return JSONResponse({"documents": docs, "total": len(docs)})


@app.post("/api/extract")
async def api_extract(
    document: UploadFile = File(...),
    holdings: UploadFile | None = File(None),
    scope: str = Form("portfolio"),
    rule_source: str = Form("extracted"),
    library_document: str = Form(""),
):
    if not document.filename:
        raise HTTPException(400, "Document file is required")
    if scope not in ("portfolio", "all"):
        raise HTTPException(400, "scope must be portfolio or all")
    if rule_source not in ("extracted", "library", "library_file"):
        raise HTTPException(400, "rule_source must be extracted, library, or library_file")

    ext = Path(document.filename).suffix.lower()
    if ext not in (".pdf", ".md", ".txt", ".csv"):
        raise HTTPException(400, "Document must be .pdf, .md, .txt, or .csv")
    if holdings and holdings.filename:
        holdings_ext = Path(holdings.filename).suffix.lower()
        if holdings_ext != ".csv":
            raise HTTPException(400, "Holdings file must be .csv")

    session_id = str(uuid.uuid4())[:8]
    upload_path = UPLOAD_DIR / session_id / Path(document.filename).name
    _save_upload(document, upload_path)

    if ext == ".csv":
        data = _import_holdings_file(upload_path, session_id)
        summary = data.get("summary", {})
        if rule_source == "extracted":
            raise HTTPException(
                422,
                "CSV-only upload cannot use uploaded guideline rules — choose Library or Library by document.",
            )
        validation = _run_validation(
            session_id,
            data,
            rule_source_mode=rule_source,
            library_document=library_document.strip() or None,
        )
        return JSONResponse(
            {
                "session_id": session_id,
                "result_type": "holdings",
                "position_count": len(data.get("positions", [])),
                "positions": data.get("positions", []),
                "summary": summary,
                "meta": data.get("meta", {}),
                "download": f"/download/{session_id}/holdings.json",
                "download_excel": f"/download/{session_id}/holdings.xlsx",
                **_validation_response(session_id, validation),
            }
        )

    try:
        result = extract_rules(upload_path, scope=scope)  # type: ignore[arg-type]
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc

    holdings_data: dict[str, Any] | None = None
    if holdings and holdings.filename:
        holdings_path = UPLOAD_DIR / session_id / Path(holdings.filename).name
        _save_upload(holdings, holdings_path)
        holdings_data = _import_holdings_file(holdings_path, session_id)
        result["holdings"] = holdings_data

    validation: dict[str, Any] | None = None
    if holdings_data:
        if rule_source == "extracted" and not result.get("rules"):
            zero = result.get("zero_rules") or {}
            doc_type = zero.get("document_type") or result.get("document_analysis", {}).get(
                "document_type", "unknown"
            )
            reason = zero.get("reason") or "No enforceable policy constraints found in document content"
            raise HTTPException(
                422,
                f"{reason} (document_type: {doc_type.replace('_', ' ')})",
            )
        extracted = result["rules"] if rule_source == "extracted" else None
        validation = _run_validation(
            session_id,
            holdings_data,
            rule_source_mode=rule_source,
            extracted_rules=extracted,
            library_document=library_document.strip() or None,
            source_document=document.filename if rule_source == "extracted" else library_document.strip() or None,
        )
        result["validation"] = validation

    out_dir = OUTPUT_DIR / session_id
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "rules.json").write_text(json.dumps(result, indent=2), encoding="utf-8")

    _results[session_id] = result
    meta = result.get("meta", {})
    response: dict[str, Any] = {
        "session_id": session_id,
        "result_type": "rules",
        "rule_count": len(result["rules"]),
        "rules": result["rules"],
        "document_analysis": result.get("document_analysis"),
        "zero_rules": result.get("zero_rules"),
        "meta": meta,
        "gap_analysis": result.get("gap_analysis", {}),
        "download": f"/download/{session_id}/rules.json",
        "download_excel": f"/download/{session_id}/rules.xlsx",
    }
    if holdings_data:
        response["holdings"] = holdings_data
        response["position_count"] = len(holdings_data.get("positions", []))
        response["holdings_download"] = f"/download/{session_id}/holdings.xlsx"
    if validation:
        response.update(_validation_response(session_id, validation))
    return JSONResponse(response)


@app.get("/api/session/{session_id}")
async def api_session(session_id: str):
    result = _results.get(session_id)
    if not result:
        raise HTTPException(404, "Session not found")
    return JSONResponse(result)


@app.get("/download/{session_id}/rules.json")
async def download_rules(session_id: str):
    path = OUTPUT_DIR / session_id / "rules.json"
    if not path.exists():
        raise HTTPException(404, "Rules not found")
    return JSONResponse(content=json.loads(path.read_text(encoding="utf-8")))


@app.get("/download/{session_id}/rules.xlsx")
async def download_rules_excel(session_id: str):
    result = _results.get(session_id)
    if not result:
        path = OUTPUT_DIR / session_id / "rules.json"
        if path.exists():
            result = json.loads(path.read_text(encoding="utf-8"))
        else:
            raise HTTPException(404, "Rules not found")

    xlsx = rules_to_excel_bytes(result)
    return Response(
        content=xlsx,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="holdings_rules.xlsx"'},
    )


@app.get("/download/{session_id}/holdings.json")
async def download_holdings_json(session_id: str):
    data = _holdings_sessions.get(session_id)
    if not data:
        path = OUTPUT_DIR / session_id / "holdings.json"
        if path.exists():
            data = json.loads(path.read_text(encoding="utf-8"))
        else:
            raise HTTPException(404, "Holdings not found")
    return JSONResponse(content=data)


@app.get("/download/{session_id}/holdings.xlsx")
async def download_holdings_excel(session_id: str):
    data = _holdings_sessions.get(session_id)
    if not data:
        path = OUTPUT_DIR / session_id / "holdings.json"
        if path.exists():
            data = json.loads(path.read_text(encoding="utf-8"))
        else:
            raise HTTPException(404, "Holdings not found")

    xlsx = holdings_to_excel_bytes(data)
    return Response(
        content=xlsx,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="portfolio_holdings.xlsx"'},
    )


@app.get("/download/{session_id}/validation.json")
async def download_validation_json(session_id: str):
    data = _validation_sessions.get(session_id)
    if not data:
        path = OUTPUT_DIR / session_id / "validation.json"
        if path.exists():
            data = json.loads(path.read_text(encoding="utf-8"))
        else:
            raise HTTPException(404, "Validation not found")
    return JSONResponse(content=data)


@app.get("/download/{session_id}/validation.xlsx")
async def download_validation_excel(session_id: str):
    data = _validation_sessions.get(session_id)
    if not data:
        path = OUTPUT_DIR / session_id / "validation.json"
        if path.exists():
            data = json.loads(path.read_text(encoding="utf-8"))
        else:
            raise HTTPException(404, "Validation not found")

    xlsx = validation_to_excel_bytes(data)
    return Response(
        content=xlsx,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="compliance_validation.xlsx"'},
    )
