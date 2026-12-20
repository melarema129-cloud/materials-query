"""Shared CSV / JSON export payloads (no UI framework dependency)."""

from __future__ import annotations

import csv
import io
import json
from typing import Any, Sequence


def record_dict(rec: Any) -> dict[str, Any]:
    if hasattr(rec, "model_dump"):
        data = rec.model_dump()
    elif isinstance(rec, dict):
        data = dict(rec)
    else:
        data = {
            "material_id": getattr(rec, "material_id", None),
            "formula": getattr(rec, "formula", None),
            "crystal_system": getattr(rec, "crystal_system", None),
            "band_gap": getattr(rec, "band_gap", None),
            "formation_energy_per_atom": getattr(rec, "formation_energy_per_atom", None),
            "density": getattr(rec, "density", None),
        }
    return {
        "material_id": data.get("material_id"),
        "formula": data.get("formula"),
        "crystal_system": data.get("crystal_system"),
        "band_gap": data.get("band_gap"),
        "formation_energy_per_atom": data.get("formation_energy_per_atom"),
        "density": data.get("density"),
    }


def build_export_csv(records: Sequence[Any]) -> bytes:
    buffer = io.StringIO()
    writer = csv.DictWriter(
        buffer,
        fieldnames=[
            "material_id",
            "formula",
            "crystal_system",
            "band_gap",
            "formation_energy_per_atom",
            "density",
        ],
        extrasaction="ignore",
    )
    writer.writeheader()
    for rec in records:
        writer.writerow(record_dict(rec))
    return buffer.getvalue().encode("utf-8-sig")


def build_export_json(
    *,
    query: dict[str, Any] | None,
    stats: dict[str, Any] | None,
    records: Sequence[Any],
) -> bytes:
    payload = {
        "query": query or {},
        "stats": stats or {},
        "records": [record_dict(rec) for rec in records],
    }
    return json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
