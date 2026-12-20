"""Streamlit UI for the materials query agent MVP — Endfield editorial theme."""

from __future__ import annotations

import os
import time
import uuid
from typing import Any

import streamlit as st
from dotenv import load_dotenv

from agent.parser import parse_natural_query
from agent.summarizer import summarize_results
from tools.mp_client import search_materials
from ui.endfield_theme import (
    bandgap_distribution_figure,
    bandgap_status_figure,
    build_export_csv,
    build_export_json,
    formation_energy_figure,
    inject_theme,
    render_banner,
    render_briefing,
    render_header_html,
    render_kpis,
    render_lattice,
    render_panel_heading,
    render_table_html,
    render_telemetry,
)

load_dotenv()

EXAMPLE_QUERIES = [
    "找带隙 1.0-1.5 eV、含锂的立方晶系材料",
    "带隙大于 1.5 的含铁正交晶系材料",
    "带隙小于 2.0 eV 的六方晶系材料，前5条",
    "Find cubic materials containing Li with band gap 1.0~1.5eV",
    "含钴和氧的三方晶系材料",
]


def _secret(name: str, default: str = "") -> str:
    value = os.getenv(name)
    if value:
        return value.strip()
    try:
        secrets = st.secrets  # type: ignore[attr-defined]
    except Exception:
        return default
    try:
        if name in secrets:
            raw = secrets[name]
            return str(raw).strip() if raw is not None else default
    except Exception:
        return default
    return default


def _llm_client() -> Any | None:
    api_key = _secret("OPENAI_API_KEY")
    if not api_key:
        return None
    try:
        from openai import OpenAI
    except Exception:
        return None
    kwargs: dict[str, Any] = {"api_key": api_key}
    base_url = _secret("OPENAI_BASE_URL")
    if base_url:
        kwargs["base_url"] = base_url
    return OpenAI(**kwargs)


def _init_state() -> None:
    defaults = {
        "query_text": EXAMPLE_QUERIES[0],
        "last_result": None,
        "pending_query": None,
        "selected_formula": None,
        "chart_mode": "bars",
        "analytic_view": "lattice",
        "show_scanline": False,
        "allow_fallback_on_error": False,
    }
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value


def _use_example(example: str) -> None:
    st.session_state.query_text = example
    st.session_state.pending_query = example


def _reset_query() -> None:
    st.session_state.query_text = ""
    st.session_state.pending_query = None
    st.session_state.last_result = None
    st.session_state.selected_formula = None
    st.session_state.show_scanline = False


def _run_query(text: str, *, mp_api_key: str | None, allow_fallback: bool) -> None:
    request_id = uuid.uuid4().hex
    t0 = time.perf_counter()
    llm_client = _llm_client()
    parse_result = parse_natural_query(
        text,
        client=llm_client,
        model=_secret("OPENAI_MODEL") or None,
        request_id=request_id,
    )
    search = search_materials(
        parse_result.query,
        api_key=mp_api_key or None,
        allow_fallback_on_error=allow_fallback,
        request_id=request_id,
    )
    summary = summarize_results(
        search.stats,
        llm_client=llm_client,
        model=_secret("OPENAI_MODEL") or None,
        request_id=request_id,
    )
    total_ms = int(round((time.perf_counter() - t0) * 1000))
    selected = None
    if search.records:
        selected = search.records[0].formula
    st.session_state.last_result = {
        "query_text": text,
        "query": parse_result.query.model_dump(),
        "warnings": list(parse_result.warnings),
        "parser_ms": parse_result.latency_ms,
        "mp_ms": search.latency_ms,
        "total_ms": total_ms,
        "parse": parse_result,
        "search": search,
        "summary": summary,
    }
    st.session_state.selected_formula = selected
    st.session_state.show_scanline = True
    st.session_state.analytic_view = "lattice"
    st.session_state.chart_mode = "bars"


def main() -> None:
    st.set_page_config(
        page_title="材料查询 QUERY_SYS",
        page_icon="▣",
        layout="wide",
    )
    _init_state()
    inject_theme()

    mp_api_key = _secret("MP_API_KEY")
    live_mode = bool(mp_api_key)
    result = st.session_state.last_result
    offline = (result is None and not live_mode) or (
        result is not None and result["search"].source == "fallback_cache"
    )
    render_header_html(offline=offline)

    with st.sidebar:
        st.caption("// STATUS")
        st.write("离线演示缓存" if offline else "Materials Project API")
        st.session_state.allow_fallback_on_error = st.toggle(
            "失败时回退离线缓存",
            value=bool(st.session_state.allow_fallback_on_error),
            help="allow_fallback_on_error。默认关闭：有 API key 时不会静默改用缓存。",
        )
        if result:
            st.caption("// FILTER")
            st.json(result["query"])
            st.caption("// WARNINGS │ " + (", ".join(result["warnings"]) or "none"))
            st.caption("// TELEMETRY")
            st.write(f"`PARSER {result['parser_ms']}ms │ MP {result['mp_ms']}ms │ TOTAL {result['total_ms']}ms`")

    scan_class = "active" if st.session_state.show_scanline else ""
    st.html(f'<div class="ef-scanline {scan_class}"></div>')

    render_panel_heading("// QUERY INPUT", "查询输入")
    search_cols = st.columns([5.2, 1.4, 1.2])
    with search_cols[0]:
        query_text = st.text_input(
            "QUERY.INPUT",
            key="query_text",
            placeholder="例如：找带隙 1.0-1.5 eV、含锂的立方晶系材料",
            label_visibility="collapsed",
        )
    with search_cols[1]:
        run_clicked = st.button("搜索", type="primary", width="stretch")
    with search_cols[2]:
        st.button("清除", on_click=_reset_query, width="stretch")

    st.caption("// PRESETS │ 示例查询")
    chip_cols = st.columns(min(3, len(EXAMPLE_QUERIES)))
    for idx, example in enumerate(EXAMPLE_QUERIES):
        chip_cols[idx % len(chip_cols)].button(
            example,
            key=f"example_{idx}",
            on_click=_use_example,
            args=(example,),
            width="stretch",
        )

    pending = st.session_state.pending_query
    active_query = pending or (query_text if run_clicked else None)
    if pending:
        st.session_state.pending_query = None
    if active_query is not None and str(active_query).strip():
        _run_query(
            str(active_query).strip(),
            mp_api_key=mp_api_key or None,
            allow_fallback=bool(st.session_state.allow_fallback_on_error),
        )
        st.rerun()

    result = st.session_state.last_result
    if not result:
        render_banner(
            [
                "选择示例查询，或输入问题后点击搜索。未配置 MP_API_KEY 时使用离线演示数据。",
            ]
        )
        render_telemetry(source="STANDBY", latency_ms=0, record_count=0)
        return

    parse_result = result["parse"]
    search = result["search"]
    summary = result["summary"]
    stats = search.stats
    query = result["query"]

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
    render_banner(banners)
    render_briefing(summary)
    render_kpis(stats)

    left, center, right = st.columns([1.15, 1.55, 1.15], gap="small")

    with left:
        render_panel_heading("// BANDGAP DISTRIBUTION", "带隙分布")
        mode = st.radio(
            "图表形式",
            options=["bars", "trend"],
            format_func=lambda x: "分布柱状" if x == "bars" else "趋势曲线",
            horizontal=True,
            key="chart_mode",
            label_visibility="collapsed",
        )
        if stats.band_gap_values:
            fig = bandgap_distribution_figure(
                stats.band_gap_values,
                query_min=query.get("band_gap_min"),
                query_max=query.get("band_gap_max"),
                mode=mode,
            )
            st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})
            if query.get("band_gap_min") is not None or query.get("band_gap_max") is not None:
                lo = query.get("band_gap_min")
                hi = query.get("band_gap_max")
                st.caption(
                    f"FILTER │ "
                    f"{lo if lo is not None else '—'} – {hi if hi is not None else '—'} eV"
                )
        else:
            st.caption("没有可用于绘制直方图的带隙值。")

    with center:
        formulas = [rec.formula for rec in search.records]
        if formulas:
            if st.session_state.selected_formula not in formulas:
                st.session_state.selected_formula = formulas[0]
            st.selectbox(
                "选定材料",
                options=formulas,
                key="selected_formula",
                label_visibility="collapsed",
            )
        render_table_html(search.records, st.session_state.selected_formula)

        csv_bytes = build_export_csv(search.records)
        json_bytes = build_export_json(
            query=result["query"],
            stats=stats.model_dump(),
            records=search.records,
        )
        dl1, dl2 = st.columns(2)
        dl1.download_button(
            "导出 CSV",
            data=csv_bytes,
            file_name="materials_query_results.csv",
            mime="text/csv",
            width="stretch",
        )
        dl2.download_button(
            "导出 JSON",
            data=json_bytes,
            file_name="materials_query_results.json",
            mime="application/json",
            width="stretch",
        )

    with right:
        render_panel_heading("// ANALYTICAL VIEW", "选定材料解析")
        selected = next(
            (rec for rec in search.records if rec.formula == st.session_state.selected_formula),
            search.records[0] if search.records else None,
        )
        view = st.radio(
            "分析视图",
            options=["lattice", "formation", "bandgap"],
            format_func=lambda x: {
                "lattice": "01 晶格",
                "formation": "02 形成能",
                "bandgap": "03 带隙",
            }[x],
            key="analytic_view",
            label_visibility="collapsed",
        )
        if selected is None:
            st.caption("这里会显示选定材料的解析视图。")
        else:
            st.html(
                f'<div class="ef-selected">SELECTED │ {selected.formula} │ '
                f'{selected.crystal_system or "—"}</div>'
            )
            if view == "lattice":
                render_lattice(selected.crystal_system)
            elif view == "formation":
                st.plotly_chart(
                    formation_energy_figure(
                        search.records,
                        selected_formula=selected.formula,
                    ),
                    width="stretch",
                    config={"displayModeBar": False},
                )
            else:
                st.plotly_chart(
                    bandgap_status_figure(
                        band_gap=selected.band_gap,
                        query_min=query.get("band_gap_min"),
                        query_max=query.get("band_gap_max"),
                    ),
                    width="stretch",
                    config={"displayModeBar": False},
                )

    render_telemetry(
        source=search.source,
        latency_ms=int(result["total_ms"]),
        record_count=len(search.records),
    )
    st.session_state.show_scanline = False


if __name__ == "__main__":
    main()
