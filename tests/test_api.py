"""FastAPI route tests for the Endfield web console."""

from __future__ import annotations

import json

from fastapi.testclient import TestClient

from server import app

client = TestClient(app)


def test_index_serves_endfield_shell():
    res = client.get("/")
    assert res.status_code == 200
    body = res.text
    assert "材料查询" in body
    assert "QUERY_SYS" in body
    assert "MAT_DB_04" in body
    assert "contour-a.svg" in body or "/static/css/app.css" in body


def test_health_endpoint():
    res = client.get("/api/health")
    assert res.status_code == 200
    data = res.json()
    assert data["ok"] is True
    assert "has_mp_key" in data


def test_query_endpoint_offline_li_cubic():
    res = client.post(
        "/api/query",
        json={
            "text": "找带隙 1.0-1.5 eV、含锂的立方晶系材料",
            "allow_fallback_on_error": True,
        },
    )
    assert res.status_code == 200
    data = res.json()
    assert data["stats"]["total_matched"] >= 1
    assert data["stats"]["most_stable_formula"] == "Li2S"
    assert any(r["formula"] == "Li2S" for r in data["records"])
    assert data["source"] in {"fallback_cache", "mp_api"}
    assert "summary" in data
    assert "total_ms" in data


def test_export_csv_and_json_roundtrip():
    query_res = client.post(
        "/api/query",
        json={"text": "找带隙 1.0-1.5 eV、含锂的立方晶系材料", "allow_fallback_on_error": True},
    )
    payload = query_res.json()
    body = {
        "query": payload["query"],
        "stats": payload["stats"],
        "records": payload["records"],
    }

    csv_res = client.post("/api/export/csv", json=body)
    assert csv_res.status_code == 200
    assert csv_res.content.startswith(b"\xef\xbb\xbf")
    assert b"material_id,formula" in csv_res.content
    assert b"Li2S" in csv_res.content

    json_res = client.post("/api/export/json", json=body)
    assert json_res.status_code == 200
    data = json.loads(json_res.content.decode("utf-8"))
    assert data["stats"]["most_stable_formula"] == "Li2S"
    assert data["records"][0]["formula"]


def test_query_rejects_empty():
    res = client.post("/api/query", json={"text": "   "})
    assert res.status_code == 422 or res.status_code == 400
