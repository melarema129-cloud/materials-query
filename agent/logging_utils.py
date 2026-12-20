"""Structured JSON logging helpers. Secrets are never written to logs."""

from __future__ import annotations

import json
import logging
import os
import sys
import time
import uuid
from typing import Any

LOGGER = logging.getLogger("materials_query_agent")

_SECRET_ENV_NAMES = ("MP_API_KEY", "OPENAI_API_KEY")


def new_request_id() -> str:
    return uuid.uuid4().hex


def monotonic_ms() -> float:
    return time.perf_counter() * 1000.0


def elapsed_ms(started_ms: float) -> int:
    return max(0, int(round(monotonic_ms() - started_ms)))


def redact_secrets(value: Any) -> Any:
    """Replace known secret values if they accidentally appear in log payloads."""
    secrets = [os.getenv(name) for name in _SECRET_ENV_NAMES]
    secrets = [s for s in secrets if s]

    def _redact(item: Any) -> Any:
        if isinstance(item, str):
            redacted = item
            for secret in secrets:
                if secret and secret in redacted:
                    redacted = redacted.replace(secret, "***")
            return redacted
        if isinstance(item, dict):
            return {k: _redact(v) for k, v in item.items() if k.lower() not in {
                "mp_api_key",
                "openai_api_key",
                "api_key",
                "authorization",
                "x-api-key",
            }}
        if isinstance(item, list):
            return [_redact(v) for v in item]
        return item

    return _redact(value)


def emit_stage_log(
    *,
    request_id: str | None,
    stage: str,
    latency_ms: int,
    source: str | None,
    fallback_used: bool,
    error_code: str | None,
    warnings: list[str] | None = None,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Emit one structured JSON log line for a pipeline stage."""
    payload: dict[str, Any] = {
        "request_id": request_id or new_request_id(),
        "stage": stage,
        "latency_ms": int(latency_ms),
        "source": source,
        "fallback_used": bool(fallback_used),
        "error_code": error_code,
        "warnings": list(warnings or []),
    }
    if extra:
        payload.update(extra)
    payload = redact_secrets(payload)
    line = json.dumps(payload, ensure_ascii=False, default=str)
    LOGGER.info(line)
    # Also print so Streamlit / CLI runs always surface the JSON line.
    print(line, file=sys.stdout, flush=True)
    return payload
