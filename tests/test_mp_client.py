"""Materials Project client, fallback, retry, and stats tests (TC-M1..M4)."""

from __future__ import annotations

from types import SimpleNamespace

import httpx
import pytest

from agent.schema import MaterialQuery
from tools import mp_client
from tools.mp_client import search_materials


class FakeResponse:
    def __init__(self, status_code: int, payload: dict | None = None):
        self.status_code = status_code
        self._payload = payload or {}

    def json(self):
        return self._payload


class FakeClient:
    def __init__(self, script):
        self.script = list(script)
        self.calls = 0

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def get(self, url, headers=None, params=None):
        self.calls += 1
        if not self.script:
            raise AssertionError("No fake HTTP responses remaining")
        item = self.script.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


@pytest.fixture
def no_sleep(monkeypatch):
    monkeypatch.setattr(mp_client, "_sleep", lambda seconds: None)


def test_tc_m1_missing_key_uses_fallback_cache_with_filtering(monkeypatch):
    monkeypatch.delenv("MP_API_KEY", raising=False)
    query = MaterialQuery(
        elements_include=["Li"],
        band_gap_min=1.0,
        band_gap_max=1.5,
        crystal_system="Cubic",
        limit=10,
    )
    result = search_materials(query, api_key=None, request_id="m1")
    assert result.source == "fallback_cache"
    assert result.api_ok is False
    assert result.records
    assert all(rec.crystal_system == "Cubic" for rec in result.records)
    assert all("Li" in (rec.elements or []) for rec in result.records)
    assert all(
        rec.band_gap is not None and 1.0 <= rec.band_gap <= 1.5
        for rec in result.records
    )
    assert result.stats.total_matched == len(result.records) or result.stats.total_matched >= len(result.records)
    assert result.stats.returned_count == len(result.records)
    assert result.stats.band_gap_values
    assert result.stats.most_stable_formula is not None


def test_tc_m2_timeout_retry_succeeds_on_third_attempt(monkeypatch, no_sleep):
    payload = {
        "data": [
            {
                "material_id": "mp-1",
                "formula_pretty": "Li2S",
                "band_gap": 1.2,
                "symmetry": {"crystal_system": "Cubic"},
                "formation_energy_per_atom": -1.5,
                "density": 1.66,
            }
        ],
        "meta": {"total_doc": 1},
    }
    script = [
        httpx.TimeoutException("timeout-1"),
        httpx.TimeoutException("timeout-2"),
        FakeResponse(200, payload),
    ]
    holder = {}

    def factory(*args, **kwargs):
        client = FakeClient(script)
        holder["client"] = client
        return client

    monkeypatch.setattr(mp_client.httpx, "Client", factory)
    query = MaterialQuery(elements_include=["Li"], limit=5)
    result = search_materials(query, api_key="test-key", request_id="m2")
    assert result.api_ok is True
    assert result.source == "mp_api"
    assert result.records[0].formula == "Li2S"
    assert holder["client"].calls == 3


def test_tc_m3_stats_over_all_samples_records_capped_at_limit(monkeypatch, no_sleep):
    rows = []
    for i in range(12):
        rows.append(
            {
                "material_id": f"mp-{i}",
                "formula_pretty": f"Li{i}O",
                "band_gap": 1.0 + i * 0.01,
                "symmetry": {"crystal_system": "Cubic"},
                "formation_energy_per_atom": -1.0 - i * 0.01,
                "density": 2.0,
            }
        )
    payload = {"data": rows, "meta": {"total_doc": 12}}

    def factory(*args, **kwargs):
        return FakeClient([FakeResponse(200, payload)])

    monkeypatch.setattr(mp_client.httpx, "Client", factory)
    query = MaterialQuery(limit=5)
    result = search_materials(query, api_key="test-key", sample_cap=200, request_id="m3")
    assert len(result.records) == 5
    assert result.stats.returned_count == 5
    assert result.stats.sampled_count == 12
    assert result.stats.total_matched == 12
    assert len(result.stats.band_gap_values) == 12
    expected_mean = sum(1.0 + i * 0.01 for i in range(12)) / 12
    assert result.stats.band_gap_mean == pytest.approx(expected_mean)
    assert result.stats.most_stable_formula == "Li11O"
    assert result.stats.most_stable_formation_energy == pytest.approx(-1.11)


def test_tc_m4_zero_results_from_live_api(monkeypatch, no_sleep):
    def factory(*args, **kwargs):
        return FakeClient([FakeResponse(200, {"data": [], "meta": {"total_doc": 0}})])

    monkeypatch.setattr(mp_client.httpx, "Client", factory)
    result = search_materials(
        MaterialQuery(elements_include=["Og"]),
        api_key="test-key",
        request_id="m4",
    )
    assert result.api_ok is True
    assert result.source == "mp_api"
    assert result.records == []
    assert result.stats.total_matched == 0
    assert result.stats.most_stable_formula is None
    assert result.stats.returned_count == 0


def test_allow_fallback_on_error_false_does_not_use_cache(monkeypatch, no_sleep):
    def factory(*args, **kwargs):
        return FakeClient([FakeResponse(503, {})] * 3)

    monkeypatch.setattr(mp_client.httpx, "Client", factory)
    result = search_materials(
        MaterialQuery(elements_include=["Li"]),
        api_key="test-key",
        allow_fallback_on_error=False,
        request_id="m-fallback-false",
    )
    assert result.api_ok is False
    assert result.source == "mp_api"
    assert result.records == []
    assert result.stats.total_matched == 0
    assert result.error_message


def test_allow_fallback_on_error_true_uses_cache(monkeypatch, no_sleep):
    def factory(*args, **kwargs):
        return FakeClient([httpx.TimeoutException("timeout")] * 3)

    monkeypatch.setattr(mp_client.httpx, "Client", factory)
    result = search_materials(
        MaterialQuery(
            elements_include=["Li"],
            band_gap_min=1.0,
            band_gap_max=1.5,
            crystal_system="Cubic",
        ),
        api_key="test-key",
        allow_fallback_on_error=True,
        request_id="m-fallback-true",
    )
    assert result.api_ok is False
    assert result.source == "fallback_cache"
    assert result.records
    assert result.error_message
    assert "fell back" in result.error_message.lower() or "fallback" in result.error_message.lower()
