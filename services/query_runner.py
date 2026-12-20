"""Run one materials query through parser → MP client → summarizer."""

from __future__ import annotations

import os
import time
import uuid
from typing import Any

from agent.parser import parse_natural_query
from agent.summarizer import summarize_results
from tools.export_payloads import record_dict
from tools.mp_client import search_materials


def _env(name: str, default: str = "") -> str:
    value = os.getenv(name)
    return value.strip() if value else default


def _llm_client() -> Any | None:
    api_key = _env("OPENAI_API_KEY")
    if not api_key:
        return None
    try:
        from openai import OpenAI
    except Exception:
        return None
    kwargs: dict[str, Any] = {"api_key": api_key}
    base_url = _env("OPENAI_BASE_URL")
    if base_url:
        kwargs["base_url"] = base_url
    return OpenAI(**kwargs)


def run_materials_query(
    text: str,
    *,
    allow_fallback_on_error: bool = False,
) -> dict[str, Any]:
    request_id = uuid.uuid4().hex
    t0 = time.perf_counter()
    llm_client = _llm_client()
    model = _env("OPENAI_MODEL") or None
    mp_api_key = _env("MP_API_KEY") or None

    parse_result = parse_natural_query(
        text,
        client=llm_client,
        model=model,
        request_id=request_id,
    )
    search = search_materials(
        parse_result.query,
        api_key=mp_api_key,
        allow_fallback_on_error=allow_fallback_on_error,
        request_id=request_id,
    )
    summary = summarize_results(
        search.stats,
        llm_client=llm_client,
        model=model,
        request_id=request_id,
    )
    total_ms = int(round((time.perf_counter() - t0) * 1000))
    query = parse_result.query.model_dump()
    stats = search.stats.model_dump()
    records = [record_dict(rec) for rec in search.records]

    banners: list[str] = []
    if search.source == "fallback_cache":
        banners.append(
            "当前结果来自离线演示缓存 fallback_sample.json，不是实时 Materials Project 数据。"
        )
    if search.error_message:
        banners.append(search.error_message)
    if parse_result.fallback_used:
        banners.append(
            f"解析使用了规则回退（{parse_result.error_code or 'RULE_FALLBACK'}）。"
        )
    if parse_result.warnings:
        banners.append("解析警告：" + ", ".join(parse_result.warnings))

    return {
        "query_text": text,
        "query": query,
        "stats": stats,
        "records": records,
        "summary": summary,
        "warnings": list(parse_result.warnings),
        "banners": banners,
        "source": search.source,
        "api_ok": search.api_ok,
        "parser_ms": parse_result.latency_ms,
        "mp_ms": search.latency_ms,
        "total_ms": total_ms,
        "fallback_used": bool(parse_result.fallback_used or search.source == "fallback_cache"),
        "has_mp_key": bool(mp_api_key),
        "request_id": request_id,
    }
