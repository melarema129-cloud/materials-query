"""Natural-language query parsing with LLM tool calls and heuristic fallback."""

from __future__ import annotations

import json
import os
import re
from typing import Any

from pydantic import BaseModel, Field

from agent.logging_utils import elapsed_ms, emit_stage_log, monotonic_ms, new_request_id
from agent.schema import (
    CRYSTAL_SYSTEMS,
    TOOL_DEFINITIONS,
    VALID_ELEMENTS,
    MaterialQuery,
    normalize_crystal_system,
    validate_and_repair_query,
)

SYSTEM_PROMPT = (
    "You extract structured materials-search filters from the user query. "
    "Call the query_materials tool exactly once. "
    "Only use these fields: elements_include, band_gap_min, band_gap_max, "
    "crystal_system, limit. Band gap values are in eV. "
    "crystal_system must be one of: "
    + ", ".join(CRYSTAL_SYSTEMS)
    + ". Do not invent filters that the user did not request. "
    "If a field is not mentioned, omit it."
)

CHINESE_ELEMENT_NAMES: dict[str, str] = {
    "锂": "Li",
    "铁": "Fe",
    "氧": "O",
    "硅": "Si",
    "钛": "Ti",
    "钴": "Co",
    "镍": "Ni",
    "锰": "Mn",
    "磷": "P",
    "氮": "N",
    "碳": "C",
    "硫": "S",
    "钠": "Na",
    "钾": "K",
    "钙": "Ca",
    "镁": "Mg",
    "铝": "Al",
    "铜": "Cu",
    "锌": "Zn",
    "氟": "F",
    "氯": "Cl",
    "氢": "H",
    "硼": "B",
    "锗": "Ge",
    "镓": "Ga",
    "砷": "As",
    "铟": "In",
    "锡": "Sn",
    "铅": "Pb",
    "钡": "Ba",
    "锶": "Sr",
    "锆": "Zr",
    "镧": "La",
}

ENGLISH_ELEMENT_NAMES: dict[str, str] = {
    "lithium": "Li",
    "iron": "Fe",
    "oxygen": "O",
    "silicon": "Si",
    "titanium": "Ti",
    "cobalt": "Co",
    "nickel": "Ni",
    "manganese": "Mn",
    "phosphorus": "P",
    "nitrogen": "N",
    "carbon": "C",
    "sulfur": "S",
    "sulphur": "S",
    "sodium": "Na",
    "potassium": "K",
    "calcium": "Ca",
    "magnesium": "Mg",
    "aluminum": "Al",
    "aluminium": "Al",
    "copper": "Cu",
    "zinc": "Zn",
    "fluorine": "F",
    "chlorine": "Cl",
    "hydrogen": "H",
    "boron": "B",
    "germanium": "Ge",
    "gallium": "Ga",
    "arsenic": "As",
    "indium": "In",
    "tin": "Sn",
    "lead": "Pb",
    "barium": "Ba",
    "strontium": "Sr",
    "zirconium": "Zr",
    "lanthanum": "La",
}

# Common English words that collide with element symbols.
_ENGLISH_STOPWORDS = frozenset(
    {
        "a", "i", "am", "an", "as", "at", "be", "by", "do", "go", "he", "if",
        "in", "is", "it", "me", "my", "no", "of", "on", "or", "so", "to", "up",
        "us", "we", "re", "os", "pa", "ta", "te", "se", "ne", "ar", "al",
        "the", "and", "for", "with", "from", "that", "this", "band", "gap",
        "limit", "top", "find", "show", "materials", "material", "crystal",
        "system", "cubic", "search", "query", "please",
    }
)

_FORMULA_TOKEN_RE = re.compile(r"^(?:[A-Z][a-z]?\d*){1,}$")
_ELEMENT_IN_FORMULA_RE = re.compile(r"[A-Z][a-z]?")
_LATIN_TOKEN_RE = re.compile(r"[A-Za-z]+")
_RANGE_RE = re.compile(
    r"(?P<lo>\d+(?:\.\d+)?)\s*(?:-|~|–|—|到|至|to)\s*(?P<hi>\d+(?:\.\d+)?)\s*(?:eV|ev)?",
    re.IGNORECASE,
)
_MIN_RE = re.compile(
    r"(?:带隙|band\s*gap|bandgap)?\s*(?:大于|高于|超过|不少于|>=|>|greater than|at least|min(?:imum)?)\s*(?P<val>\d+(?:\.\d+)?)\s*(?:eV|ev)?",
    re.IGNORECASE,
)
_MAX_RE = re.compile(
    r"(?:带隙|band\s*gap|bandgap)?\s*(?:小于|低于|不超过|<=|<|less than|at most|max(?:imum)?)\s*(?P<val>\d+(?:\.\d+)?)\s*(?:eV|ev)?",
    re.IGNORECASE,
)
_LIMIT_RE = re.compile(
    r"(?:前\s*(?P<n1>\d+)\s*条)|(?:limit\s*[:=]?\s*(?P<n2>\d+))|(?:top\s*(?P<n3>\d+))|(?:(?P<n4>\d+)\s*条)",
    re.IGNORECASE,
)


class ParseResult(BaseModel):
    query: MaterialQuery
    warnings: list[str] = Field(default_factory=list)
    parse_ok: bool
    fallback_used: bool
    error_code: str | None = None
    latency_ms: int


def _append_unique(items: list[str], value: str) -> None:
    if value not in items:
        items.append(value)


def _extract_elements(text: str) -> list[str]:
    found: list[str] = []

    chinese_hits: list[tuple[int, str]] = []
    for name, symbol in CHINESE_ELEMENT_NAMES.items():
        start = 0
        while True:
            idx = text.find(name, start)
            if idx < 0:
                break
            chinese_hits.append((idx, symbol))
            start = idx + len(name)
    for _, symbol in sorted(chinese_hits, key=lambda item: item[0]):
        _append_unique(found, symbol)

    lowered = text.lower()
    english_hits: list[tuple[int, str]] = []
    for name, symbol in ENGLISH_ELEMENT_NAMES.items():
        match = re.search(rf"\b{name}\b", lowered)
        if match:
            english_hits.append((match.start(), symbol))
    for _, symbol in sorted(english_hits, key=lambda item: item[0]):
        _append_unique(found, symbol)

    for token in _LATIN_TOKEN_RE.findall(text):
        lower = token.lower()
        if lower in ENGLISH_ELEMENT_NAMES:
            continue
        if lower in _ENGLISH_STOPWORDS and not token.isupper():
            continue
        if lower in _ENGLISH_STOPWORDS and len(token) == 1:
            continue

        if token.isupper() and len(token) <= 2:
            symbol = token[0] + token[1:].lower() if len(token) == 2 else token
            if symbol in VALID_ELEMENTS:
                _append_unique(found, symbol)
                continue

        if len(token) <= 2:
            symbol = token[0].upper() + token[1:].lower() if len(token) == 2 else token.upper()
            # Require chemistry-like casing for short symbols: Li, FE, li is ok if not a stopword.
            chemistry_like = token[0].isupper() or token.isupper() or token.islower()
            if (
                chemistry_like
                and symbol in VALID_ELEMENTS
                and lower not in _ENGLISH_STOPWORDS
            ):
                # Avoid matching lowercase two-letter English fragments accidentally,
                # except well-known lowercase chemistry tokens such as "li"/"fe".
                if token.islower() and len(token) == 2 and lower not in {
                    "li", "fe", "si", "ti", "co", "ni", "mn", "na", "ca", "mg",
                    "cu", "zn", "ga", "ge", "sn", "pb", "ba", "sr", "zr", "la",
                }:
                    continue
                if token.islower() and len(token) == 1:
                    continue
                _append_unique(found, symbol)
                continue

        if _FORMULA_TOKEN_RE.fullmatch(token):
            symbols = _ELEMENT_IN_FORMULA_RE.findall(token)
            if symbols and all(sym in VALID_ELEMENTS for sym in symbols):
                # Reject tokens that look like ordinary capitalized English words.
                if token[0].isupper() and token[1:].islower() and len(token) > 2:
                    continue
                for sym in symbols:
                    _append_unique(found, sym)

    return found


def _extract_band_gap(text: str) -> tuple[float | None, float | None]:
    range_match = _RANGE_RE.search(text)
    if range_match:
        return float(range_match.group("lo")), float(range_match.group("hi"))

    band_gap_min = None
    band_gap_max = None
    min_match = _MIN_RE.search(text)
    if min_match:
        band_gap_min = float(min_match.group("val"))
    max_match = _MAX_RE.search(text)
    if max_match:
        band_gap_max = float(max_match.group("val"))
    return band_gap_min, band_gap_max


def _extract_crystal_system(text: str) -> str | None:
    # Prefer longer aliases by scanning known phrases.
    candidates = [
        "立方晶系", "四方晶系", "正交晶系", "六方晶系", "三方晶系", "单斜晶系", "三斜晶系",
        "立方", "四方", "正交", "六方", "三方", "单斜", "三斜",
        "cubic", "tetragonal", "orthorhombic", "hexagonal", "trigonal",
        "monoclinic", "triclinic",
    ]
    lowered = text.lower()
    for phrase in candidates:
        haystack = lowered if phrase.isascii() else text
        needle = phrase.lower() if phrase.isascii() else phrase
        if needle in haystack:
            normalized = normalize_crystal_system(phrase)
            if normalized:
                return normalized
    return None


def _extract_limit(text: str) -> int | None:
    match = _LIMIT_RE.search(text)
    if not match:
        return None
    for key in ("n1", "n2", "n3", "n4"):
        value = match.group(key)
        if value:
            return int(value)
    return None


def heuristic_fallback_query(text: str) -> tuple[MaterialQuery, list[str]]:
    payload: dict[str, Any] = {
        "elements_include": _extract_elements(text or ""),
    }
    band_gap_min, band_gap_max = _extract_band_gap(text or "")
    if band_gap_min is not None:
        payload["band_gap_min"] = band_gap_min
    if band_gap_max is not None:
        payload["band_gap_max"] = band_gap_max
    crystal_system = _extract_crystal_system(text or "")
    if crystal_system:
        payload["crystal_system"] = crystal_system
    limit = _extract_limit(text or "")
    if limit is not None:
        payload["limit"] = limit
    return validate_and_repair_query(payload)


def _default_model(model: str | None) -> str:
    return model or os.getenv("OPENAI_MODEL") or "gpt-4o-mini"


def _build_default_client() -> Any | None:
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        return None
    try:
        from openai import OpenAI
    except Exception:
        return None
    kwargs: dict[str, Any] = {"api_key": api_key}
    base_url = os.getenv("OPENAI_BASE_URL")
    if base_url:
        kwargs["base_url"] = base_url
    return OpenAI(**kwargs)


def _classify_llm_error(exc: BaseException) -> str:
    name = type(exc).__name__.lower()
    message = str(exc).lower()
    status = getattr(exc, "status_code", None) or getattr(exc, "status", None)
    if "timeout" in name or "timeout" in message or isinstance(exc, TimeoutError):
        return "LLM_TIMEOUT"
    if status in (401, 403) or "auth" in name or "unauthorized" in message or "invalid api key" in message:
        return "LLM_AUTH_ERROR"
    return "RULE_FALLBACK"


def _message_from_response(response: Any) -> Any:
    if response is None:
        return None
    if isinstance(response, dict):
        choices = response.get("choices") or []
        if not choices:
            return response.get("message")
        first = choices[0]
        if isinstance(first, dict):
            return first.get("message") or first
        return getattr(first, "message", first)
    choices = getattr(response, "choices", None) or []
    if not choices:
        return getattr(response, "message", None)
    first = choices[0]
    return getattr(first, "message", first)


def _extract_tool_arguments(response: Any) -> tuple[Any, str | None]:
    message = _message_from_response(response)
    if message is None:
        return None, "empty LLM response"

    tool_calls = None
    content = None
    if isinstance(message, dict):
        tool_calls = message.get("tool_calls")
        content = message.get("content")
        function_call = message.get("function_call")
    else:
        tool_calls = getattr(message, "tool_calls", None)
        content = getattr(message, "content", None)
        function_call = getattr(message, "function_call", None)

    raw_args = None
    if tool_calls:
        first = tool_calls[0]
        if isinstance(first, dict):
            function = first.get("function") or {}
            raw_args = function.get("arguments")
        else:
            function = getattr(first, "function", None)
            raw_args = getattr(function, "arguments", None) if function is not None else None
    elif function_call is not None:
        if isinstance(function_call, dict):
            raw_args = function_call.get("arguments")
        else:
            raw_args = getattr(function_call, "arguments", None)
    elif content:
        raw_args = content

    if raw_args is None or raw_args == "":
        return None, "missing tool arguments"
    if isinstance(raw_args, dict):
        return raw_args, None
    if not isinstance(raw_args, str):
        return None, "tool arguments are not JSON"
    try:
        parsed = json.loads(raw_args)
    except json.JSONDecodeError as exc:
        return None, f"INVALID_JSON: {exc}"
    if not isinstance(parsed, dict):
        return None, "SCHEMA_ERROR: tool arguments must be a JSON object"
    return parsed, None


def _chat_complete(client: Any, **kwargs: Any) -> Any:
    if hasattr(client, "chat") and hasattr(client.chat, "completions"):
        return client.chat.completions.create(**kwargs)
    if hasattr(client, "create_chat_completion"):
        return client.create_chat_completion(**kwargs)
    if callable(client):
        return client(**kwargs)
    raise TypeError("Unsupported LLM client: expected an OpenAI-compatible client")


def _call_llm(
    client: Any,
    *,
    model: str,
    messages: list[dict[str, Any]],
) -> Any:
    return _chat_complete(
        client,
        model=model,
        messages=messages,
        tools=TOOL_DEFINITIONS,
        tool_choice={"type": "function", "function": {"name": "query_materials"}},
        temperature=0,
    )


def parse_natural_query(
    text: str,
    client: Any | None = None,
    model: str | None = None,
    request_id: str | None = None,
) -> ParseResult:
    started = monotonic_ms()
    rid = request_id or new_request_id()
    warnings: list[str] = []
    source = "heuristic"
    fallback_used = False
    error_code: str | None = None
    parse_ok = True
    query = MaterialQuery()

    try:
        if text is None or not str(text).strip():
            query = MaterialQuery()
            parse_ok = False
            fallback_used = True
            error_code = "EMPTY_INPUT"
            source = "empty"
        else:
            active_client = client if client is not None else _build_default_client()
            if active_client is None:
                query, warnings = heuristic_fallback_query(text)
                parse_ok = True
                fallback_used = True
                error_code = "RULE_FALLBACK"
                source = "heuristic"
            else:
                model_name = _default_model(model)
                messages: list[dict[str, Any]] = [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": str(text)},
                ]
                parsed_payload: dict[str, Any] | None = None
                last_reason = "unknown parse failure"
                underlying = None
                try:
                    for attempt in range(2):
                        response = _call_llm(active_client, model=model_name, messages=messages)
                        payload, extract_error = _extract_tool_arguments(response)
                        if extract_error:
                            last_reason = extract_error
                            underlying = (
                                "INVALID_JSON"
                                if extract_error.startswith("INVALID_JSON")
                                else "SCHEMA_ERROR"
                            )
                        else:
                            try:
                                query, warnings = validate_and_repair_query(payload)
                                parsed_payload = payload
                                break
                            except Exception as exc:  # pragma: no cover - defensive
                                last_reason = f"SCHEMA_ERROR: {exc}"
                                underlying = "SCHEMA_ERROR"
                        if attempt == 0:
                            messages.append(
                                {
                                    "role": "user",
                                    "content": (
                                        "The previous tool arguments were invalid: "
                                        f"{last_reason}. Call query_materials again with "
                                        "corrected JSON arguments only."
                                    ),
                                }
                            )
                    if parsed_payload is None:
                        query, warnings = heuristic_fallback_query(text)
                        parse_ok = True
                        fallback_used = True
                        error_code = "RULE_FALLBACK"
                        source = "heuristic"
                        warnings = list(warnings) + [f"llm_parse_failed:{underlying or 'SCHEMA_ERROR'}"]
                    else:
                        source = "llm"
                        parse_ok = True
                        fallback_used = False
                        error_code = None
                except Exception as exc:
                    underlying = _classify_llm_error(exc)
                    query, warnings = heuristic_fallback_query(text)
                    parse_ok = True
                    fallback_used = True
                    error_code = "RULE_FALLBACK"
                    source = "heuristic"
                    warnings = list(warnings) + [f"llm_error:{underlying}"]
    except Exception:
        query, warnings = heuristic_fallback_query(text or "")
        parse_ok = True
        fallback_used = True
        error_code = "RULE_FALLBACK"
        source = "heuristic"

    latency = elapsed_ms(started)
    emit_stage_log(
        request_id=rid,
        stage="parser",
        latency_ms=latency,
        source=source,
        fallback_used=fallback_used,
        error_code=error_code,
        warnings=warnings,
    )
    return ParseResult(
        query=query,
        warnings=warnings,
        parse_ok=parse_ok,
        fallback_used=fallback_used,
        error_code=error_code,
        latency_ms=latency,
    )
