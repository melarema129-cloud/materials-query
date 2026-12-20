"""Endfield light editorial theme helpers, charts, SVG lattices, and exports."""

from __future__ import annotations

import html
from pathlib import Path
from typing import Any, Iterable, Sequence

import plotly.graph_objects as go
import streamlit as st
import streamlit.components.v1 as components

from tools.export_payloads import build_export_csv, build_export_json, record_dict

_CSS_PATH = Path(__file__).with_name("endfield.css")
# From endfield-ui-skill assets/tokens.json (light theme).
SIGNAL = "#FFFA00"
INK = "#161616"
MUTED = "#5C5C5C"
HAIRLINE = "#D9D9D6"
PAPER = "#F4F4F2"
TRACE = "#161616"  # light-theme "here" line (= ink); yellow is fill-only


def load_theme_css() -> str:
    return _CSS_PATH.read_text(encoding="utf-8")


THEME_CSS = load_theme_css()


def inject_theme() -> None:
    st.html(f"<style>{load_theme_css()}</style>")
    # Three-colour strip: page start only (skill rule).
    st.html('<div class="ef-tri" aria-hidden="true"><i></i><i></i><i></i></div>')


def _esc(value: Any) -> str:
    return html.escape("" if value is None else str(value), quote=True)


def _record_dict(rec: Any) -> dict[str, Any]:
    return record_dict(rec)


def bin_band_gaps(
    values: Iterable[float],
    *,
    edges: Sequence[float] | None = None,
) -> list[tuple[str, float, float, int]]:
    edges = list(edges or (0.0, 0.5, 1.0, 1.5, 2.0, 2.5))
    counts = [0 for _ in range(len(edges) - 1)]
    for raw in values:
        try:
            value = float(raw)
        except (TypeError, ValueError):
            continue
        for idx in range(len(edges) - 1):
            lo, hi = edges[idx], edges[idx + 1]
            if lo <= value < hi or (idx == len(edges) - 2 and value == hi):
                counts[idx] += 1
                break
    rows: list[tuple[str, float, float, int]] = []
    for idx, count in enumerate(counts):
        lo, hi = edges[idx], edges[idx + 1]
        rows.append((f"{lo:.1f}-{hi:.1f}", lo, hi, count))
    return rows


def _range_highlight(
    lo: float,
    hi: float,
    query_min: float | None,
    query_max: float | None,
) -> bool:
    if query_min is None and query_max is None:
        return False
    qmin = 0.0 if query_min is None else float(query_min)
    qmax = 20.0 if query_max is None else float(query_max)
    return not (hi <= qmin or lo >= qmax)


def bandgap_distribution_figure(
    values: Sequence[float],
    *,
    query_min: float | None = None,
    query_max: float | None = None,
    mode: str = "bars",
) -> go.Figure:
    bins = bin_band_gaps(values)
    labels = [row[0] for row in bins]
    counts = [row[3] for row in bins]
    colors = [
        SIGNAL if _range_highlight(row[1], row[2], query_min, query_max) else "#E4E4E0"
        for row in bins
    ]
    fig = go.Figure()
    if mode == "trend":
        fig.add_trace(
            go.Scatter(
                x=labels,
                y=counts,
                mode="lines+markers",
                line=dict(color=TRACE, width=2),
                marker=dict(size=8, color=INK),
                fill="tozeroy",
                fillcolor="rgba(255,250,0,0.18)",
                hovertemplate="%{x} eV<br>Count %{y}<extra></extra>",
            )
        )
    else:
        fig.add_trace(
            go.Bar(
                x=counts,
                y=labels,
                orientation="h",
                marker=dict(color=colors, line=dict(width=0)),
                hovertemplate="%{y} eV<br>Count %{x}<extra></extra>",
            )
        )
    axis = dict(
        gridcolor="rgba(217,217,214,0.9)",
        zeroline=False,
        tickfont=dict(family="Saira, sans-serif", color=MUTED, size=11),
        title_font=dict(family="Saira, sans-serif", color=MUTED, size=11),
    )
    fig.update_layout(
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        margin=dict(l=10, r=18, t=10, b=10),
        height=280,
        showlegend=False,
        font=dict(family="Saira, Noto Sans SC, sans-serif", color=INK),
        hoverlabel=dict(
            bgcolor="#FFFFFF",
            bordercolor=HAIRLINE,
            font=dict(family="Saira, sans-serif", color=INK, size=11),
        ),
        xaxis={**axis, "title": "COUNT" if mode != "trend" else "BAND GAP BIN"},
        yaxis={
            **axis,
            "title": "BAND GAP (eV)" if mode != "trend" else "COUNT",
            "autorange": "reversed" if mode != "trend" else True,
        },
        bargap=0.28,
    )
    return fig


def formation_energy_figure(
    records: Sequence[Any],
    *,
    selected_formula: str | None = None,
) -> go.Figure:
    rows = []
    for rec in records:
        data = _record_dict(rec)
        energy = data.get("formation_energy_per_atom")
        if energy is None:
            continue
        rows.append((str(data.get("formula") or "?"), float(energy)))
    rows.sort(key=lambda item: item[1])
    formulas = [item[0] for item in rows]
    energies = [item[1] for item in rows]
    colors = [
        SIGNAL if selected_formula and formula == selected_formula else "#E4E4E0"
        for formula in formulas
    ]
    fig = go.Figure(
        data=[
            go.Bar(
                x=energies,
                y=formulas,
                orientation="h",
                marker=dict(color=colors),
                hovertemplate="%{y}<br>%{x:.3f} eV/atom<extra></extra>",
            )
        ]
    )
    fig.update_layout(
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        margin=dict(l=10, r=18, t=10, b=10),
        height=280,
        showlegend=False,
        xaxis=dict(
            title="FORMATION ENERGY (eV/atom)",
            gridcolor="rgba(217,217,214,0.9)",
            tickfont=dict(family="Saira, sans-serif", color=MUTED, size=11),
        ),
        yaxis=dict(
            autorange="reversed",
            tickfont=dict(family="Saira, sans-serif", color=MUTED, size=11),
        ),
        bargap=0.35,
    )
    return fig


def bandgap_status_figure(
    *,
    band_gap: float | None,
    query_min: float | None,
    query_max: float | None,
) -> go.Figure:
    qmin = 0.0 if query_min is None else float(query_min)
    qmax = 2.5 if query_max is None else float(query_max)
    value = None if band_gap is None else float(band_gap)
    xmax = max(2.5, qmax, value or 0.0) + 0.3
    fig = go.Figure()
    fig.add_shape(
        type="rect",
        x0=qmin,
        x1=qmax,
        y0=0.35,
        y1=0.65,
        fillcolor="rgba(255,250,0,0.22)",
        line=dict(color=TRACE, width=1),
    )
    fig.add_annotation(
        x=(qmin + qmax) / 2,
        y=0.78,
        text="QUERY RANGE",
        showarrow=False,
        font=dict(family="Saira, sans-serif", size=11, color=MUTED),
    )
    if value is not None:
        fig.add_trace(
            go.Scatter(
                x=[value],
                y=[0.5],
                mode="markers+text",
                marker=dict(size=14, color=INK, symbol="diamond"),
                text=[f"{value:.2f} eV"],
                textposition="top center",
                hovertemplate="Band gap %{x:.2f} eV<extra></extra>",
            )
        )
    fig.update_layout(
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        margin=dict(l=10, r=18, t=20, b=30),
        height=220,
        showlegend=False,
        xaxis=dict(
            range=[0, xmax],
            title="BAND GAP (eV)",
            gridcolor="rgba(217,217,214,0.9)",
            tickfont=dict(family="Saira, sans-serif", color=MUTED, size=11),
        ),
        yaxis=dict(visible=False, range=[0, 1]),
    )
    return fig


def crystal_lattice_svg(crystal_system: str | None) -> str:
    system = (crystal_system or "Cubic").strip().lower()
    label = _esc(crystal_system or "Unknown")
    # Minimal original wireframes — not game assets.
    if system.startswith("hex"):
        nodes = [
            (80, 40), (140, 40), (170, 90), (140, 140), (80, 140), (50, 90),
            (95, 70), (125, 70), (140, 100), (125, 120), (95, 120), (80, 100),
        ]
        edges = [
            (0, 1), (1, 2), (2, 3), (3, 4), (4, 5), (5, 0),
            (6, 7), (7, 8), (8, 9), (9, 10), (10, 11), (11, 6),
            (0, 6), (1, 7), (2, 8), (3, 9), (4, 10), (5, 11),
        ]
    elif system.startswith("tet"):
        nodes = [(70, 50), (150, 50), (150, 130), (70, 130), (95, 30), (175, 30), (175, 110), (95, 110)]
        edges = [(0, 1), (1, 2), (2, 3), (3, 0), (4, 5), (5, 6), (6, 7), (7, 4), (0, 4), (1, 5), (2, 6), (3, 7)]
    elif system.startswith("ortho"):
        nodes = [(55, 60), (145, 60), (145, 135), (55, 135), (90, 35), (180, 35), (180, 110), (90, 110)]
        edges = [(0, 1), (1, 2), (2, 3), (3, 0), (4, 5), (5, 6), (6, 7), (7, 4), (0, 4), (1, 5), (2, 6), (3, 7)]
    elif system.startswith("mono") or system.startswith("tri"):
        nodes = [(60, 70), (150, 55), (165, 130), (70, 145), (95, 40), (185, 25), (200, 100), (105, 115)]
        edges = [(0, 1), (1, 2), (2, 3), (3, 0), (4, 5), (5, 6), (6, 7), (7, 4), (0, 4), (1, 5), (2, 6), (3, 7)]
    else:
        # Cubic / default
        nodes = [(70, 70), (150, 70), (150, 150), (70, 150), (100, 40), (180, 40), (180, 120), (100, 120)]
        edges = [(0, 1), (1, 2), (2, 3), (3, 0), (4, 5), (5, 6), (6, 7), (7, 4), (0, 4), (1, 5), (2, 6), (3, 7)]

    lines = []
    for a, b in edges:
        x1, y1 = nodes[a]
        x2, y2 = nodes[b]
        lines.append(
            f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="#161616" stroke-width="1.4" />'
        )
    dots = []
    for x, y in nodes:
        dots.append(
            f'<circle cx="{x}" cy="{y}" r="4.2" fill="#FFFA00" stroke="#161616" stroke-width="1" />'
        )
    # st.html() sanitizes away <svg>; components.html keeps the wireframe.
    return f"""
    <div class="ef-lattice" style="font-family:Saira,Noto Sans SC,sans-serif;border:1px solid #D9D9D6;background:#FFFFFF;padding:0;">
      <svg viewBox="0 0 240 190" width="100%" height="240" role="img" aria-label="{label} lattice">
        <rect x="8" y="8" width="224" height="174" fill="#FFFFFF" stroke="#D9D9D6" />
        {''.join(lines)}
        {''.join(dots)}
        <text x="16" y="178" fill="#5C5C5C" font-family="Saira, sans-serif" font-size="11" letter-spacing="1.5">{label} LATTICE</text>
      </svg>
    </div>
    """


def render_lattice(crystal_system: str | None) -> None:
    components.html(crystal_lattice_svg(crystal_system), height=260, scrolling=False)


def render_header_html(*, offline: bool, build_label: str = "2026.12.20") -> None:
    status = "OFFLINE CACHE" if offline else "READY"
    st.html(
        f"""
        <div class="ef-header">
          <div>
            <div class="ef-kicker">// QUERY_SYS</div>
            <h1 class="ef-title">材料查询</h1>
            <p class="ef-kicker">EXTRACT_MODE │ {_esc(build_label)}</p>
            <div class="ef-status"><span class="dot"></span>{_esc(status)}</div>
          </div>
        </div>
        """
    )


def render_banner(lines: Iterable[str]) -> None:
    items = [line for line in lines if line]
    if not items:
        return
    body = "".join(f"<p>{_esc(line)}</p>" for line in items)
    st.html(
        f"""
        <div class="ef-banner reveal stagger-1">
          <span class="flag" aria-hidden="true"></span>
          <div>
            <div class="ef-kicker">// NOTICE</div>
            {body}
          </div>
        </div>
        """
    )


def render_briefing(summary: str) -> None:
    st.html(
        f"""
        <div class="ef-brief reveal stagger-1">
          <div class="ef-kicker">// SUMMARY</div>
          <p>{_esc(summary)}</p>
        </div>
        """
    )


def render_kpis(stats: Any) -> None:
    total = int(getattr(stats, "total_matched", 0) or 0)
    sampled = int(getattr(stats, "sampled_count", 0) or 0)
    fill = 8 if total == 0 else min(100, max(12, int(round((sampled / max(total, 1)) * 100))))
    mean = getattr(stats, "band_gap_mean", None)
    mean_text = "n/a" if mean is None else f"{float(mean):.2f} eV"
    formula = getattr(stats, "most_stable_formula", None) or "—"
    energy = getattr(stats, "most_stable_formation_energy", None)
    badge = "" if energy is None else f'<span class="ef-badge">({float(energy):.3f} eV/atom)</span>'
    st.html(
        f"""
        <div class="ef-kpi-grid">
          <div class="ef-kpi reveal stagger-1">
            <div class="label">01 // MATCHES</div>
            <div class="value ef-num">{total}</div>
            <div class="meta">符合条件材料 │ 抽样 {sampled}</div>
            <div class="ef-progress"><span style="--fill:{fill}%"></span></div>
          </div>
          <div class="ef-kpi reveal stagger-2">
            <div class="label">02 // MEAN BANDGAP</div>
            <div class="value ef-num">{_esc(mean_text)}</div>
            <div class="meta">平均带隙</div>
          </div>
          <div class="ef-kpi reveal stagger-3">
            <div class="label">03 // STABLE REF</div>
            <div class="value ef-num">{_esc(formula)}</div>
            <div class="meta">最稳定材料</div>
            {badge}
          </div>
        </div>
        """
    )


def render_panel_heading(en: str, zh: str) -> None:
    st.html(
        f"""
        <div class="ef-panel-title">{_esc(en)}</div>
        <div class="ef-cn-title">{_esc(zh)}</div>
        """
    )


def render_table_html(records: Sequence[Any], selected_formula: str | None) -> None:
    if not records:
        st.html(
            '<div class="ef-panel">'
            '<div class="ef-panel-title">// MATERIAL RECORDS</div>'
            '<div class="ef-cn-title">材料数据列表</div>'
            "<p>这里会列出符合条件的材料记录。</p>"
            "</div>"
        )
        return
    rows = []
    for idx, rec in enumerate(records, start=1):
        data = _record_dict(rec)
        active = "active" if selected_formula and data.get("formula") == selected_formula else ""
        bg = "—" if data.get("band_gap") is None else f"{float(data['band_gap']):.2f}"
        fe = (
            "—"
            if data.get("formation_energy_per_atom") is None
            else f"{float(data['formation_energy_per_atom']):.3f}"
        )
        dens = "—" if data.get("density") is None else f"{float(data['density']):.2f}"
        rows.append(
            f"<tr class='{active}'>"
            f"<td class='ef-num'>{idx:02d}</td>"
            f"<td>{_esc(data.get('formula'))}</td>"
            f"<td>{_esc(data.get('crystal_system') or '—')}</td>"
            f"<td class='ef-num'>{bg}</td>"
            f"<td class='ef-num'>{fe}</td>"
            f"<td class='ef-num'>{dens}</td>"
            "</tr>"
        )
    st.html(
        f"""
        <div class="ef-panel reveal stagger-3">
          <div class="ef-panel-title">// MATERIAL RECORDS │ 01-{len(records):02d}</div>
          <div class="ef-cn-title">材料数据列表</div>
          <table class="ef-table">
            <thead>
              <tr>
                <th>No.</th>
                <th>材料</th>
                <th>晶系</th>
                <th>带隙 (eV)</th>
                <th>形成能 (eV/atom)</th>
                <th>密度</th>
              </tr>
            </thead>
            <tbody>{''.join(rows)}</tbody>
          </table>
        </div>
        """
    )


def render_telemetry(
    *,
    source: str,
    latency_ms: int,
    record_count: int,
) -> None:
    st.html(
        f"""
        <div class="ef-telemetry">
          SOURCE {_esc(source.upper())} │ LATENCY {_esc(latency_ms)}ms │ RECORDS {_esc(record_count)}
        </div>
        """
    )
