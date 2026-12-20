"""FastAPI primary web app for the materials query Endfield console."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from services.query_runner import run_materials_query
from tools.export_payloads import build_export_csv, build_export_json

load_dotenv()

ROOT = Path(__file__).resolve().parent
WEB = ROOT / "web"
STATIC = WEB / "static"

app = FastAPI(title="Materials Query SYS", version="2.4")
app.mount("/static", StaticFiles(directory=str(STATIC)), name="static")


class QueryRequest(BaseModel):
    text: str = Field(min_length=1)
    allow_fallback_on_error: bool = False


class ExportBody(BaseModel):
    query: dict[str, Any] | None = None
    stats: dict[str, Any] | None = None
    records: list[dict[str, Any]] = Field(default_factory=list)


@app.get("/")
def index() -> FileResponse:
    return FileResponse(WEB / "index.html")


@app.get("/api/health")
def health() -> dict[str, Any]:
    return {
        "ok": True,
        "has_mp_key": bool(os.getenv("MP_API_KEY")),
        "has_openai_key": bool(os.getenv("OPENAI_API_KEY")),
    }


@app.post("/api/query")
def api_query(body: QueryRequest) -> dict[str, Any]:
    text = body.text.strip()
    if not text:
        raise HTTPException(status_code=400, detail="empty query")
    return run_materials_query(
        text,
        allow_fallback_on_error=body.allow_fallback_on_error,
    )


@app.post("/api/export/csv")
def api_export_csv(body: ExportBody) -> Response:
    payload = build_export_csv(body.records)
    return Response(
        content=payload,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="materials_query_results.csv"'},
    )


@app.post("/api/export/json")
def api_export_json(body: ExportBody) -> Response:
    payload = build_export_json(
        query=body.query,
        stats=body.stats,
        records=body.records,
    )
    return Response(
        content=payload,
        media_type="application/json; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="materials_query_results.json"'},
    )


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "server:app",
        host=os.getenv("HOST", "127.0.0.1"),
        port=int(os.getenv("PORT", "8000")),
        reload=False,
    )
