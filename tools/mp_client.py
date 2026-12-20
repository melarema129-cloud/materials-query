"""Materials Project Summary REST client with retries and offline fallback."""

from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path
from typing import Any, Literal

import httpx
from pydantic import BaseModel, Field

from agent.logging_utils import elapsed_ms, emit_stage_log, monotonic_ms, new_request_id
from agent.schema import VALID_ELEMENTS, MaterialQuery

MP_SUMMARY_URL = "https://api.materialsproject.org/materials/summary/"
FALLBACK_PATH = Path(__file__).resolve().parent.parent / "data" / "fallback_sample.json"
RETRY_DELAYS_S = (0.5, 1.0, 2.0)
_FORMULA_ELEMENT_RE = re.compile(r"[A-Z][a-z]?")


class MaterialRecord(BaseModel):
    material_id: str
    formula: str
    band_gap: float | None = None
    crystal_system: str | None = None
    formation_energy_per_atom: float | None = None
    density: float | None = None
    elements: list[str] | None = None


class QueryStats(BaseModel):
    total_matched: int
    sampled_count: int
    returned_count: int
    is_truncated: bool = False
    band_gap_mean: float | None = None
    band_gap_values: list[float] = Field(default_factory=list)
    most_stable_formula: str | None = None
    most_stable_formation_energy: float | None = None


class SearchResponse(BaseModel):
    records: list[MaterialRecord]
    stats: QueryStats
    source: Literal["mp_api", "fallback_cache"]
    api_ok: bool
    error_message: str | None = None
    latency_ms: int


def _sleep(seconds: float) -> None:
    time.sleep(seconds)


def empty_stats() -> QueryStats:
    return QueryStats(
        total_matched=0,
        sampled_count=0,
        returned_count=0,
        is_truncated=False,
        band_gap_mean=None,
        band_gap_values=[],
        most_stable_formula=None,
        most_stable_formation_energy=None,
    )


def elements_from_formula(formula: str) -> list[str]:
    found: list[str] = []
    seen: set[str] = set()
    for symbol in _FORMULA_ELEMENT_RE.findall(formula or ""):
        if symbol in VALID_ELEMENTS and symbol not in seen:
            seen.add(symbol)
            found.append(symbol)
    return found


def record_elements(record: MaterialRecord | dict[str, Any]) -> list[str]:
    if isinstance(record, MaterialRecord):
        if record.elements:
            return list(record.elements)
        return elements_from_formula(record.formula)
    elements = record.get("elements")
    if isinstance(elements, list) and elements:
        return [str(x) for x in elements]
    formula = str(record.get("formula") or record.get("formula_pretty") or "")
    return elements_from_formula(formula)


def _coerce_optional_float(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _crystal_system_from_raw(raw: dict[str, Any]) -> str | None:
    if raw.get("crystal_system"):
        return str(raw["crystal_system"])
    symmetry = raw.get("symmetry")
    if isinstance(symmetry, dict) and symmetry.get("crystal_system"):
        return str(symmetry["crystal_system"])
    if isinstance(symmetry, str) and symmetry:
        return symmetry
    return None


def normalize_record(raw: dict[str, Any]) -> MaterialRecord:
    formula = str(raw.get("formula") or raw.get("formula_pretty") or "")
    elements = raw.get("elements")
    if not isinstance(elements, list) or not elements:
        elements = elements_from_formula(formula)
    return MaterialRecord(
        material_id=str(raw.get("material_id") or ""),
        formula=formula,
        band_gap=_coerce_optional_float(raw.get("band_gap")),
        crystal_system=_crystal_system_from_raw(raw),
        formation_energy_per_atom=_coerce_optional_float(raw.get("formation_energy_per_atom")),
        density=_coerce_optional_float(raw.get("density")),
        elements=list(elements),
    )


def load_fallback_records(path: Path | None = None) -> list[MaterialRecord]:
    target = path or FALLBACK_PATH
    try:
        payload = json.loads(target.read_text(encoding="utf-8"))
    except Exception:
        return []
    if isinstance(payload, dict):
        rows = payload.get("data") or payload.get("records") or []
    else:
        rows = payload
    records: list[MaterialRecord] = []
    for row in rows:
        if isinstance(row, dict):
            try:
                records.append(normalize_record(row))
            except Exception:
                continue
    return records


def record_matches_query(record: MaterialRecord, query: MaterialQuery) -> bool:
    if query.elements_include:
        present = set(record_elements(record))
        if not set(query.elements_include).issubset(present):
            return False
    if query.band_gap_min is not None or query.band_gap_max is not None:
        if record.band_gap is None:
            return False
        if query.band_gap_min is not None and record.band_gap < query.band_gap_min:
            return False
        if query.band_gap_max is not None and record.band_gap > query.band_gap_max:
            return False
    if query.crystal_system and record.crystal_system != query.crystal_system:
        return False
    return True


def compute_stats(
    fetched: list[MaterialRecord],
    *,
    total_matched: int,
    returned_count: int,
) -> QueryStats:
    sampled_count = len(fetched)
    band_gap_values = [r.band_gap for r in fetched if r.band_gap is not None]
    band_gap_mean = (
        sum(band_gap_values) / len(band_gap_values) if band_gap_values else None
    )
    stable_candidates = [
        r for r in fetched if r.formation_energy_per_atom is not None
    ]
    most_stable_formula = None
    most_stable_formation_energy = None
    if stable_candidates:
        best = min(stable_candidates, key=lambda r: r.formation_energy_per_atom)  # type: ignore[arg-type, return-value]
        most_stable_formula = best.formula
        most_stable_formation_energy = best.formation_energy_per_atom
    return QueryStats(
        total_matched=int(total_matched),
        sampled_count=sampled_count,
        returned_count=int(returned_count),
        is_truncated=int(total_matched) > sampled_count,
        band_gap_mean=band_gap_mean,
        band_gap_values=band_gap_values,
        most_stable_formula=most_stable_formula,
        most_stable_formation_energy=most_stable_formation_energy,
    )


def _filter_fallback(
    query: MaterialQuery,
    sample_cap: int,
) -> tuple[list[MaterialRecord], QueryStats]:
    all_records = load_fallback_records()
    matched = [r for r in all_records if record_matches_query(r, query)]
    total_matched = len(matched)
    fetched = matched[: max(0, sample_cap)]
    returned = fetched[: query.limit]
    stats = compute_stats(
        fetched,
        total_matched=total_matched,
        returned_count=len(returned),
    )
    return returned, stats


def _build_params(query: MaterialQuery, sample_cap: int) -> dict[str, Any]:
    params: dict[str, Any] = {
        "_limit": sample_cap,
        "_fields": (
            "material_id,formula_pretty,band_gap,symmetry,"
            "formation_energy_per_atom,density"
        ),
    }
    if query.elements_include:
        params["elements"] = ",".join(query.elements_include)
    if query.band_gap_min is not None:
        params["band_gap_min"] = query.band_gap_min
    if query.band_gap_max is not None:
        params["band_gap_max"] = query.band_gap_max
    if query.crystal_system:
        params["crystal_system"] = query.crystal_system
    return params


def _parse_api_payload(payload: Any) -> tuple[list[MaterialRecord], int | None]:
    if not isinstance(payload, dict):
        return [], None
    rows = payload.get("data") or []
    records: list[MaterialRecord] = []
    for row in rows:
        if isinstance(row, dict):
            try:
                records.append(normalize_record(row))
            except Exception:
                continue
    meta = payload.get("meta") if isinstance(payload.get("meta"), dict) else {}
    total_doc = meta.get("total_doc")
    try:
        total_matched = int(total_doc) if total_doc is not None else None
    except (TypeError, ValueError):
        total_matched = None
    return records, total_matched


def _should_retry_status(status_code: int) -> bool:
    return status_code == 429 or status_code >= 500


def _fetch_from_api(
    query: MaterialQuery,
    *,
    api_key: str,
    sample_cap: int,
    max_retries: int,
    timeout_s: float,
) -> tuple[list[MaterialRecord], int | None, str | None]:
    headers = {
        "X-API-KEY": api_key,
        "Accept": "application/json",
        # Cloudflare in front of the API rejects the default httpx user-agent with 403
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/120.0 Safari/537.36"
        ),
    }
    params = _build_params(query, sample_cap)
    attempts = max(1, int(max_retries))
    last_error = "Materials Project API request failed"

    try:
        with httpx.Client(timeout=timeout_s) as client:
            for attempt in range(attempts):
                try:
                    response = client.get(MP_SUMMARY_URL, headers=headers, params=params)
                    if _should_retry_status(response.status_code):
                        last_error = f"Materials Project API HTTP {response.status_code}"
                        if attempt < attempts - 1:
                            _sleep(RETRY_DELAYS_S[min(attempt, len(RETRY_DELAYS_S) - 1)])
                            continue
                        return [], None, last_error
                    if response.status_code >= 400:
                        return [], None, f"Materials Project API HTTP {response.status_code}"
                    try:
                        payload = response.json()
                    except Exception:
                        return [], None, "Materials Project API returned invalid JSON"
                    records, total_matched = _parse_api_payload(payload)
                    return records, total_matched, None
                except (TimeoutError, httpx.TimeoutException) as exc:
                    last_error = f"Materials Project API timeout: {exc.__class__.__name__}"
                    if attempt < attempts - 1:
                        _sleep(RETRY_DELAYS_S[min(attempt, len(RETRY_DELAYS_S) - 1)])
                        continue
                    return [], None, last_error
                except httpx.HTTPError as exc:
                    last_error = f"Materials Project API error: {exc.__class__.__name__}"
                    if attempt < attempts - 1:
                        _sleep(RETRY_DELAYS_S[min(attempt, len(RETRY_DELAYS_S) - 1)])
                        continue
                    return [], None, last_error
                except Exception as exc:
                    return [], None, f"Materials Project API error: {exc.__class__.__name__}"
    except Exception as exc:
        return [], None, f"Materials Project API error: {exc.__class__.__name__}"
    return [], None, last_error


def search_materials(
    query: MaterialQuery,
    api_key: str | None = None,
    sample_cap: int = 200,
    max_retries: int = 3,
    timeout_s: float = 15.0,
    allow_fallback_on_error: bool = False,
    request_id: str | None = None,
) -> SearchResponse:
    started = monotonic_ms()
    rid = request_id or new_request_id()
    warnings: list[str] = []
    source: Literal["mp_api", "fallback_cache"] = "fallback_cache"
    api_ok = False
    error_message: str | None = None
    error_code: str | None = None
    fallback_used = False
    records: list[MaterialRecord] = []
    stats = empty_stats()

    try:
        key = api_key if api_key is not None else os.getenv("MP_API_KEY")
        key = key.strip() if isinstance(key, str) else key

        if not key:
            records, stats = _filter_fallback(query, sample_cap)
            source = "fallback_cache"
            api_ok = False
            fallback_used = True
            error_code = "MISSING_API_KEY"
            error_message = "MP_API_KEY is missing; using offline fallback_sample.json"
            warnings.append("missing_api_key")
        else:
            fetched, total_from_api, api_error = _fetch_from_api(
                query,
                api_key=key,
                sample_cap=sample_cap,
                max_retries=max_retries,
                timeout_s=timeout_s,
            )
            if api_error:
                error_message = api_error
                api_ok = False
                if "timeout" in api_error.lower():
                    error_code = "API_TIMEOUT"
                elif "429" in api_error:
                    error_code = "API_RATE_LIMIT"
                elif "HTTP 5" in api_error:
                    error_code = "API_SERVER_ERROR"
                else:
                    error_code = "API_ERROR"
                if allow_fallback_on_error:
                    records, stats = _filter_fallback(query, sample_cap)
                    source = "fallback_cache"
                    fallback_used = True
                    error_message = (
                        f"{api_error}; fell back to offline fallback_sample.json"
                    )
                    warnings.append("api_error_fallback")
                else:
                    records = []
                    stats = empty_stats()
                    source = "mp_api"
                    fallback_used = False
            else:
                source = "mp_api"
                api_ok = True
                fallback_used = False
                sampled = fetched[: max(0, sample_cap)]
                total_matched = (
                    total_from_api if total_from_api is not None else len(sampled)
                )
                returned = sampled[: query.limit]
                records = returned
                stats = compute_stats(
                    sampled,
                    total_matched=total_matched,
                    returned_count=len(returned),
                )
                if stats.total_matched == 0:
                    warnings.append("no_results")
    except Exception as exc:
        api_ok = False
        error_code = "API_ERROR"
        error_message = f"Search failed: {exc.__class__.__name__}"
        if allow_fallback_on_error or not (
            api_key if api_key is not None else os.getenv("MP_API_KEY")
        ):
            try:
                records, stats = _filter_fallback(query, sample_cap)
                source = "fallback_cache"
                fallback_used = True
            except Exception:
                records = []
                stats = empty_stats()
                source = "fallback_cache"
                fallback_used = True
        else:
            records = []
            stats = empty_stats()
            source = "mp_api"
            fallback_used = False

    latency = elapsed_ms(started)
    emit_stage_log(
        request_id=rid,
        stage="mp_client",
        latency_ms=latency,
        source=source,
        fallback_used=fallback_used,
        error_code=error_code,
        warnings=warnings,
    )
    return SearchResponse(
        records=records,
        stats=stats,
        source=source,
        api_ok=api_ok,
        error_message=error_message,
        latency_ms=latency,
    )
