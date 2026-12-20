"""Export helper tests for CSV / JSON download payloads."""

from __future__ import annotations

import json

from tools.mp_client import MaterialRecord, QueryStats
from tools.export_payloads import build_export_csv, build_export_json


def _records() -> list[MaterialRecord]:
    return [
        MaterialRecord(
            material_id="mp-1153",
            formula="Li2S",
            band_gap=1.2,
            crystal_system="Cubic",
            formation_energy_per_atom=-1.512,
            density=1.66,
            elements=["Li", "S"],
        ),
        MaterialRecord(
            material_id="mp-2286",
            formula="Li2Se",
            band_gap=1.3,
            crystal_system="Cubic",
            formation_energy_per_atom=-1.401,
            density=2.95,
            elements=["Li", "Se"],
        ),
    ]


def test_build_export_csv_utf8_bom_and_headers():
    payload = build_export_csv(_records())
    assert payload.startswith(b"\xef\xbb\xbf")
    text = payload.decode("utf-8-sig")
    assert "material_id,formula,crystal_system,band_gap,formation_energy_per_atom,density" in text
    assert "mp-1153,Li2S,Cubic,1.2,-1.512,1.66" in text
    assert "Li2Se" in text


def test_build_export_json_contains_query_stats_records():
    stats = QueryStats(
        total_matched=2,
        sampled_count=2,
        returned_count=2,
        band_gap_mean=1.25,
        band_gap_values=[1.2, 1.3],
        most_stable_formula="Li2S",
        most_stable_formation_energy=-1.512,
    )
    query = {
        "elements_include": ["Li"],
        "band_gap_min": 1.0,
        "band_gap_max": 1.5,
        "crystal_system": "Cubic",
        "limit": 10,
    }
    payload = json.loads(
        build_export_json(query=query, stats=stats.model_dump(), records=_records()).decode("utf-8")
    )
    assert payload["query"]["elements_include"] == ["Li"]
    assert payload["stats"]["total_matched"] == 2
    assert payload["stats"]["most_stable_formula"] == "Li2S"
    assert payload["records"][0]["formula"] == "Li2S"
    assert "elements" not in payload["records"][0]
