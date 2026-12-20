"""Deterministic, anti-hallucination one-sentence summaries."""

from __future__ import annotations

import os
import re
from typing import Any

from agent.logging_utils import elapsed_ms, emit_stage_log, monotonic_ms, new_request_id
from tools.mp_client import QueryStats

ZERO_RESULT_MESSAGE = (
    "未找到匹配材料。建议放宽带隙范围或去掉晶系限制后重试。"
)

_NUMBER_RE = re.compile(r"-?\d+(?:\.\d+)?")


def build_summary_prompt_payload(stats: QueryStats) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "total_matched": stats.total_matched,
        "band_gap_mean": stats.band_gap_mean,
        "most_stable_formula": stats.most_stable_formula,
        "most_stable_formation_energy": stats.most_stable_formation_energy,
    }
    if stats.is_truncated:
        payload["sampled_count"] = stats.sampled_count
    return payload


def _format_optional_float(value: float | None, digits: int) -> str | None:
    if value is None:
        return None
    return f"{value:.{digits}f}"


def build_deterministic_summary(stats: QueryStats) -> str:
    if stats.total_matched == 0:
        return ZERO_RESULT_MESSAGE

    parts = [f"共找到 {stats.total_matched} 条材料"]
    if stats.band_gap_mean is not None:
        parts.append(f"平均带隙 {stats.band_gap_mean:.2f} eV")
    else:
        parts.append("平均带隙未知")

    if stats.most_stable_formula and stats.most_stable_formation_energy is not None:
        parts.append(
            "形成能最稳定的是 "
            f"{stats.most_stable_formula}"
            f"（{stats.most_stable_formation_energy:.3f} eV/atom）"
        )
    elif stats.most_stable_formula:
        parts.append(f"形成能最稳定的是 {stats.most_stable_formula}")

    sentence = "，".join(parts) + "。"
    if stats.is_truncated:
        sentence = sentence[:-1] + f"（统计基于前 {stats.sampled_count} 条样本）。"
    return sentence


def _allowed_numbers(stats: QueryStats) -> list[float]:
    allowed: list[float] = [float(stats.total_matched)]
    if stats.band_gap_mean is not None:
        allowed.append(float(f"{stats.band_gap_mean:.2f}"))
        allowed.append(float(stats.band_gap_mean))
    if stats.most_stable_formation_energy is not None:
        allowed.append(float(f"{stats.most_stable_formation_energy:.3f}"))
        allowed.append(float(stats.most_stable_formation_energy))
    if stats.is_truncated:
        allowed.append(float(stats.sampled_count))
    payload = build_summary_prompt_payload(stats)
    for value in payload.values():
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            allowed.append(float(value))
    return allowed


def _number_allowed(raw: str, allowed: list[float]) -> bool:
    try:
        value = float(raw)
    except ValueError:
        return False
    for candidate in allowed:
        if abs(value - candidate) <= 1e-9:
            return True
        # Accept formatted equivalents such as 1.2 vs 1.20.
        if abs(value - round(candidate, 2)) <= 1e-9:
            return True
        if abs(value - round(candidate, 3)) <= 1e-9:
            return True
    return False


def verify_llm_summary(text: str, stats: QueryStats) -> bool:
    if not text or not str(text).strip():
        return False
    output = str(text).strip()
    if stats.most_stable_formula and stats.most_stable_formula not in output:
        return False
    allowed = _allowed_numbers(stats)
    for raw in _NUMBER_RE.findall(output):
        if not _number_allowed(raw, allowed):
            return False
    return True


def _extract_llm_text(response: Any) -> str:
    if response is None:
        return ""
    if isinstance(response, str):
        return response
    if isinstance(response, dict):
        choices = response.get("choices") or []
        if choices:
            message = choices[0].get("message") if isinstance(choices[0], dict) else None
            if isinstance(message, dict):
                return str(message.get("content") or "")
        return str(response.get("content") or "")
    choices = getattr(response, "choices", None) or []
    if choices:
        message = getattr(choices[0], "message", None)
        if message is not None:
            return str(getattr(message, "content", "") or "")
    return str(getattr(response, "content", "") or "")


def _chat_complete(client: Any, **kwargs: Any) -> Any:
    if hasattr(client, "chat") and hasattr(client.chat, "completions"):
        return client.chat.completions.create(**kwargs)
    if hasattr(client, "create_chat_completion"):
        return client.create_chat_completion(**kwargs)
    if callable(client):
        return client(**kwargs)
    raise TypeError("Unsupported LLM client")


def _polish_with_llm(
    stats: QueryStats,
    llm_client: Any,
    model: str | None,
) -> str:
    payload = build_summary_prompt_payload(stats)
    model_name = model or os.getenv("OPENAI_MODEL") or "gpt-4o-mini"
    response = _chat_complete(
        llm_client,
        model=model_name,
        temperature=0,
        messages=[
            {
                "role": "system",
                "content": (
                    "Rewrite the materials query statistics as exactly one sentence. "
                    "Use only the provided JSON fields. Do not invent numbers, formulas, "
                    "or extra metrics. Keep every numeric value unchanged."
                ),
            },
            {
                "role": "user",
                "content": str(payload),
            },
        ],
    )
    return _extract_llm_text(response).strip()


def summarize_results(
    stats: QueryStats,
    llm_client: Any | None = None,
    model: str | None = None,
    request_id: str | None = None,
) -> str:
    started = monotonic_ms()
    rid = request_id or new_request_id()
    warnings: list[str] = []
    source = "template"
    fallback_used = False
    error_code: str | None = None
    summary = ZERO_RESULT_MESSAGE

    try:
        if stats.total_matched == 0:
            summary = ZERO_RESULT_MESSAGE
            source = "template"
        else:
            summary = build_deterministic_summary(stats)
            source = "template"
            if llm_client is not None:
                try:
                    polished = _polish_with_llm(stats, llm_client, model)
                    if verify_llm_summary(polished, stats):
                        summary = polished
                        source = "llm"
                    else:
                        fallback_used = True
                        error_code = "HALLUCINATION_GUARD"
                        warnings.append("llm_summary_rejected")
                        source = "template"
                except Exception:
                    fallback_used = True
                    error_code = "LLM_SUMMARY_ERROR"
                    warnings.append("llm_summary_failed")
                    source = "template"
    except Exception:
        summary = ZERO_RESULT_MESSAGE if stats.total_matched == 0 else build_deterministic_summary(stats)
        fallback_used = True
        error_code = "SUMMARY_ERROR"
        source = "template"

    emit_stage_log(
        request_id=rid,
        stage="summarizer",
        latency_ms=elapsed_ms(started),
        source=source,
        fallback_used=fallback_used,
        error_code=error_code,
        warnings=warnings,
    )
    return summary
