"""Parser, retry, and heuristic fallback tests (TC-P1..P4)."""

from __future__ import annotations

import json
from types import SimpleNamespace

from agent.parser import heuristic_fallback_query, parse_natural_query


class FakeCompletions:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        if not self.responses:
            raise AssertionError("No fake LLM responses remaining")
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


class FakeClient:
    def __init__(self, responses):
        self.chat = SimpleNamespace(completions=FakeCompletions(responses))


def _tool_response(arguments):
    if not isinstance(arguments, str):
        arguments = json.dumps(arguments)
    function = SimpleNamespace(name="query_materials", arguments=arguments)
    tool_call = SimpleNamespace(function=function)
    message = SimpleNamespace(content=None, tool_calls=[tool_call])
    choice = SimpleNamespace(message=message)
    return SimpleNamespace(choices=[choice])


def test_tc_p1_valid_tool_call():
    client = FakeClient(
        [
            _tool_response(
                {
                    "elements_include": ["Li"],
                    "band_gap_min": 1.0,
                    "band_gap_max": 1.5,
                    "crystal_system": "Cubic",
                    "limit": 10,
                }
            )
        ]
    )
    result = parse_natural_query(
        "找带隙 1.0-1.5 eV、含锂的立方晶系材料",
        client=client,
        request_id="p1",
    )
    assert result.parse_ok is True
    assert result.fallback_used is False
    assert result.error_code is None
    assert result.query.elements_include == ["Li"]
    assert result.query.band_gap_min == 1.0
    assert result.query.band_gap_max == 1.5
    assert result.query.crystal_system == "Cubic"
    assert len(client.chat.completions.calls) == 1


def test_tc_p2_invalid_json_then_retry_success():
    client = FakeClient(
        [
            _tool_response("{not-json"),
            _tool_response(
                {
                    "elements_include": ["Fe"],
                    "crystal_system": "Orthorhombic",
                    "band_gap_min": 1.5,
                }
            ),
        ]
    )
    result = parse_natural_query("含铁正交材料", client=client, request_id="p2")
    assert result.parse_ok is True
    assert result.fallback_used is False
    assert result.query.elements_include == ["Fe"]
    assert result.query.crystal_system == "Orthorhombic"
    assert len(client.chat.completions.calls) == 2


def test_tc_p3_persistent_invalid_json_falls_back_to_rules():
    client = FakeClient(
        [
            _tool_response("{bad"),
            _tool_response("still-bad"),
        ]
    )
    result = parse_natural_query(
        "找带隙 1.0-1.5 eV、含锂的立方晶系材料",
        client=client,
        request_id="p3",
    )
    assert result.fallback_used is True
    assert result.error_code == "RULE_FALLBACK"
    assert result.parse_ok is True
    assert result.query.elements_include == ["Li"]
    assert result.query.crystal_system == "Cubic"
    assert result.query.band_gap_min == 1.0
    assert result.query.band_gap_max == 1.5
    assert len(client.chat.completions.calls) == 2


def test_tc_p4_empty_input():
    result = parse_natural_query("   ", request_id="p4")
    assert result.parse_ok is False
    assert result.fallback_used is True
    assert result.error_code == "EMPTY_INPUT"
    assert result.query.limit == 10
    assert result.query.elements_include == []


def test_heuristic_extracts_chinese_elements_and_filters():
    query, warnings = heuristic_fallback_query(
        "找带隙 1.0-1.5 eV、含锂的立方晶系材料"
    )
    assert query.elements_include == ["Li"]
    assert query.band_gap_min == 1.0
    assert query.band_gap_max == 1.5
    assert query.crystal_system == "Cubic"
    assert "dropped_invalid_elements" not in warnings


def test_heuristic_does_not_false_match_common_english_words():
    query, _ = heuristic_fallback_query(
        "Find materials in the cubic system with band gap greater than 1.5"
    )
    assert "In" not in query.elements_include
    assert query.crystal_system == "Cubic"
    assert query.band_gap_min == 1.5


def test_no_api_key_uses_rule_fallback(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    result = parse_natural_query("含锂的立方晶系材料", client=None, request_id="rules")
    assert result.fallback_used is True
    assert result.error_code == "RULE_FALLBACK"
    assert result.parse_ok is True
    assert result.query.elements_include == ["Li"]
    assert result.query.crystal_system == "Cubic"


def test_llm_timeout_falls_back(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    client = FakeClient([TimeoutError("timed out")])
    result = parse_natural_query("含锂材料", client=client, request_id="timeout")
    assert result.fallback_used is True
    assert result.error_code == "RULE_FALLBACK"
    assert result.query.elements_include == ["Li"]
