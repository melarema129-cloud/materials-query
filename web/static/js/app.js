/**
 * Materials Query Endfield console — native HTML/CSS/JS frontend.
 * Motions follow endfield-ui-skill (snap / mech / short durations).
 */

const PRESETS = [
  "找带隙 1.0-1.5 eV、含锂的立方晶系材料",
  "带隙大于 1.5 的含铁正交晶系材料",
  "带隙小于 2.0 eV 的六方晶系材料，前5条",
  "Find cubic materials containing Li with band gap 1.0~1.5eV",
  "含钴和氧的三方晶系材料",
];

const BIN_EDGES = [0.0, 0.5, 1.0, 1.5, 2.0, 2.5];
const reduceMotion = matchMedia("(prefers-reduced-motion: reduce)").matches;

const state = {
  result: null,
  chartMode: "bars",
  selectedIndex: 0,
  analyticView: "lattice",
  binFilter: null,
};

const $ = (sel) => document.querySelector(sel);
const $$ = (sel) => [...document.querySelectorAll(sel)];

function esc(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function fmt(n, digits = 2) {
  if (n == null || Number.isNaN(Number(n))) return "—";
  return Number(n).toFixed(digits);
}

function keywordFromQuery(query) {
  if (!query) return "KEYWORD: —";
  const parts = [];
  if (query.elements_include?.length) parts.push(query.elements_include.join("+"));
  if (query.crystal_system) parts.push(String(query.crystal_system).toUpperCase());
  if (query.band_gap_min != null || query.band_gap_max != null) {
    parts.push(`${query.band_gap_min ?? "—"}–${query.band_gap_max ?? "—"} eV`);
  }
  return `KEYWORD: ${parts.join(" + ") || "—"}`;
}

function binBandGaps(values) {
  const counts = Array(BIN_EDGES.length - 1).fill(0);
  for (const raw of values || []) {
    const v = Number(raw);
    if (Number.isNaN(v)) continue;
    for (let i = 0; i < BIN_EDGES.length - 1; i += 1) {
      const lo = BIN_EDGES[i];
      const hi = BIN_EDGES[i + 1];
      if (lo <= v && (v < hi || (i === BIN_EDGES.length - 2 && v === hi))) {
        counts[i] += 1;
        break;
      }
    }
  }
  return counts.map((count, i) => ({
    label: `${BIN_EDGES[i].toFixed(1)}-${BIN_EDGES[i + 1].toFixed(1)}`,
    lo: BIN_EDGES[i],
    hi: BIN_EDGES[i + 1],
    count,
  }));
}

function rangeHits(lo, hi, qmin, qmax) {
  if (qmin == null && qmax == null) return false;
  const a = qmin == null ? 0 : Number(qmin);
  const b = qmax == null ? 20 : Number(qmax);
  return !(hi <= a || lo >= b);
}

function rollNumber(el, target, { duration = 200, digits = 0, isText = false } = {}) {
  if (!el) return;
  if (isText || reduceMotion) {
    el.textContent = String(target);
    return;
  }
  const end = Number(target);
  if (Number.isNaN(end)) {
    el.textContent = String(target);
    return;
  }
  const start = performance.now();
  const from = 0;
  const step = (now) => {
    const t = Math.min(1, (now - start) / duration);
    const value = from + (end - from) * t;
    el.textContent = digits > 0 ? value.toFixed(digits) : String(Math.round(value));
    if (t < 1) requestAnimationFrame(step);
    else el.textContent = digits > 0 ? end.toFixed(digits) : String(Math.round(end));
  };
  requestAnimationFrame(step);
}

function latticeGeometry(system) {
  const s = String(system || "Cubic").toLowerCase();
  if (s.startsWith("hex")) {
    return {
      nodes: [
        [80, 40], [140, 40], [170, 90], [140, 140], [80, 140], [50, 90],
        [95, 70], [125, 70], [140, 100], [125, 120], [95, 120], [80, 100],
      ],
      edges: [
        [0, 1], [1, 2], [2, 3], [3, 4], [4, 5], [5, 0],
        [6, 7], [7, 8], [8, 9], [9, 10], [10, 11], [11, 6],
        [0, 6], [1, 7], [2, 8], [3, 9], [4, 10], [5, 11],
      ],
    };
  }
  if (s.startsWith("tet")) {
    return {
      nodes: [[70, 50], [150, 50], [150, 130], [70, 130], [95, 30], [175, 30], [175, 110], [95, 110]],
      edges: [[0, 1], [1, 2], [2, 3], [3, 0], [4, 5], [5, 6], [6, 7], [7, 4], [0, 4], [1, 5], [2, 6], [3, 7]],
    };
  }
  if (s.startsWith("ortho")) {
    return {
      nodes: [[55, 60], [145, 60], [145, 135], [55, 135], [90, 35], [180, 35], [180, 110], [90, 110]],
      edges: [[0, 1], [1, 2], [2, 3], [3, 0], [4, 5], [5, 6], [6, 7], [7, 4], [0, 4], [1, 5], [2, 6], [3, 7]],
    };
  }
  if (s.startsWith("mono") || s.startsWith("tri")) {
    return {
      nodes: [[60, 70], [150, 55], [165, 130], [70, 145], [95, 40], [185, 25], [200, 100], [105, 115]],
      edges: [[0, 1], [1, 2], [2, 3], [3, 0], [4, 5], [5, 6], [6, 7], [7, 4], [0, 4], [1, 5], [2, 6], [3, 7]],
    };
  }
  return {
    nodes: [[70, 70], [150, 70], [150, 150], [70, 150], [100, 40], [180, 40], [180, 120], [100, 120]],
    edges: [[0, 1], [1, 2], [2, 3], [3, 0], [4, 5], [5, 6], [6, 7], [7, 4], [0, 4], [1, 5], [2, 6], [3, 7]],
  };
}

function renderLattice(system) {
  const label = esc(system || "Unknown");
  const { nodes, edges } = latticeGeometry(system);
  const lines = edges
    .map(([a, b]) => {
      const [x1, y1] = nodes[a];
      const [x2, y2] = nodes[b];
      return `<line class="ef-lattice-edge" x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" />`;
    })
    .join("");
  const dots = nodes
    .map(([x, y], i) => `<circle class="ef-lattice-node" cx="${x}" cy="${y}" r="4.2" style="animation-delay:${i * 18}ms" />`)
    .join("");
  return `
    <div class="stage-inner">
      <svg viewBox="0 0 240 190" role="img" aria-label="${label} lattice">
        <g class="lattice-spin">${lines}${dots}</g>
        <text x="16" y="178" fill="#5C5C5C" font-family="Saira,sans-serif" font-size="11" letter-spacing="1.5">${label} LATTICE</text>
      </svg>
    </div>`;
}

function renderFormation(records, selectedFormula) {
  const rows = records
    .filter((r) => r.formation_energy_per_atom != null)
    .map((r) => ({ formula: r.formula, energy: Number(r.formation_energy_per_atom) }))
    .sort((a, b) => a.energy - b.energy);
  if (!rows.length) {
    return `<div class="stage-inner"><p style="padding:1rem;color:#5c5c5c">这里会显示形成能对比。</p></div>`;
  }
  const min = Math.min(...rows.map((r) => r.energy));
  const max = Math.max(...rows.map((r) => r.energy));
  const span = Math.max(0.001, max - min);
  const h = Math.max(180, rows.length * 28 + 40);
  const bars = rows
    .map((r, i) => {
      const y = 24 + i * 28;
      const w = 40 + ((r.energy - min) / span) * 140;
      const active = r.formula === selectedFormula;
      return `
        <text x="8" y="${y + 12}" class="axis">${esc(r.formula)}</text>
        <rect x="70" y="${y}" width="${w}" height="16" fill="${active ? "#FFFA00" : "#E4E4E0"}" class="bar-wipe" style="animation-delay:${i * 30}ms" />
        <text x="${76 + w}" y="${y + 12}" class="axis">${r.energy.toFixed(3)}</text>`;
    })
    .join("");
  return `
    <div class="stage-inner">
      <svg viewBox="0 0 260 ${h}" height="${Math.min(220, h)}">${bars}</svg>
    </div>`;
}

function renderBandgapStatus(record, query) {
  const qmin = query?.band_gap_min ?? 0;
  const qmax = query?.band_gap_max ?? 2.5;
  const value = record?.band_gap;
  const xmax = Math.max(2.5, qmax, value ?? 0) + 0.3;
  const x = (v) => 30 + (v / xmax) * 200;
  const marker = value == null
    ? ""
    : `<circle cx="${x(value)}" cy="90" r="6" fill="#161616" />
       <text x="${x(value)}" y="72" text-anchor="middle" class="axis">${Number(value).toFixed(2)} eV</text>`;
  return `
    <div class="stage-inner">
      <svg viewBox="0 0 260 180">
        <rect x="${x(qmin)}" y="70" width="${Math.max(4, x(qmax) - x(qmin))}" height="40"
          fill="rgba(255,250,0,0.22)" stroke="#161616" stroke-width="1" />
        <text x="${(x(qmin) + x(qmax)) / 2}" y="58" text-anchor="middle" class="axis">QUERY RANGE</text>
        <line x1="30" y1="110" x2="230" y2="110" stroke="#D8DDE4" />
        <text x="30" y="128" class="axis">0</text>
        <text x="220" y="128" class="axis">${xmax.toFixed(1)}</text>
        ${marker}
        <text x="30" y="160" class="axis">BAND GAP STATUS</text>
      </svg>
    </div>`;
}

function renderChart() {
  const host = $("#bandgapChart");
  if (!host || !state.result) return;
  const bins = binBandGaps(state.result.stats.band_gap_values);
  const q = state.result.query || {};
  const maxCount = Math.max(1, ...bins.map((b) => b.count));

  if (state.chartMode === "trend") {
    const pts = bins.map((b, i) => {
      const x = 40 + (i / Math.max(1, bins.length - 1)) * 200;
      const y = 200 - (b.count / maxCount) * 150;
      return [x, y];
    });
    const d = pts.map((p, i) => `${i ? "L" : "M"}${p[0]},${p[1]}`).join(" ");
    const area = `${d} L${pts.at(-1)[0]},200 L${pts[0][0]},200 Z`;
    host.innerHTML = `
      <svg viewBox="0 0 280 240">
        <path class="trend" d="${area}" />
        ${pts.map((p) => `<circle cx="${p[0]}" cy="${p[1]}" r="4" fill="#161616" />`).join("")}
        ${bins.map((b, i) => `<text x="${pts[i][0]}" y="220" text-anchor="middle" class="axis">${b.label}</text>`).join("")}
      </svg>`;
    return;
  }

  const bars = bins
    .map((b, i) => {
      const y = 28 + i * 36;
      const w = Math.max(2, (b.count / maxCount) * 170);
      const isTarget = rangeHits(b.lo, b.hi, q.band_gap_min, q.band_gap_max);
      const focused = state.binFilter && state.binFilter.lo === b.lo && state.binFilter.hi === b.hi;
      const dim = state.binFilter && !focused;
      const cls = ["bar", "bar-wipe", isTarget ? "is-target" : "", focused ? "is-focus" : "", dim ? "is-dim" : ""]
        .filter(Boolean)
        .join(" ");
      const bracket = isTarget
        ? `<path class="bracket" d="M78 ${y - 4} H70 V${y + 20} H78" />
           <path class="bracket" d="M${78 + w + 8} ${y - 4} H${86 + w} V${y + 20} H${78 + w + 8}" />
           <text x="${90 + w}" y="${y + 12}" class="axis">[ TARGET RANGE ]</text>`
        : "";
      return `
        <text x="8" y="${y + 12}" class="axis">${b.label}</text>
        <rect class="${cls}" data-lo="${b.lo}" data-hi="${b.hi}" data-count="${b.count}" x="78" y="${y}" width="${w}" height="16"
          style="animation-delay:${i * 40}ms" />
        <text x="${84 + w}" y="${y + 12}" class="axis">${b.count}</text>
        ${bracket}`;
    })
    .join("");

  host.innerHTML = `<svg viewBox="0 0 300 240">${bars}</svg>`;
  host.querySelectorAll(".bar").forEach((el) => {
    el.addEventListener("click", () => {
      const lo = Number(el.dataset.lo);
      const hi = Number(el.dataset.hi);
      const count = Number(el.getAttribute("data-count") || "0");
      if (count <= 0) return;
      if (state.binFilter && state.binFilter.lo === lo && state.binFilter.hi === hi) {
        state.binFilter = null;
      } else {
        state.binFilter = { lo, hi };
      }
      renderTable();
      renderChart();
      $("#filterTag").hidden = !state.binFilter;
    });
  });
}

function visibleRecords() {
  const records = state.result?.records || [];
  if (!state.binFilter) return records.map((r, i) => ({ r, i }));
  return records
    .map((r, i) => ({ r, i }))
    .filter(({ r }) => {
      const v = Number(r.band_gap);
      if (Number.isNaN(v)) return false;
      return v >= state.binFilter.lo && v < state.binFilter.hi + 1e-9;
    });
}

function renderTable(animate = false) {
  const body = $("#recordsBody");
  if (!body || !state.result) return;
  const rows = visibleRecords();
  body.innerHTML = rows
    .map(({ r, i }, order) => {
      const active = i === state.selectedIndex ? "is-active" : "";
      return `<tr class="${active}" data-index="${i}" style="--i:${order}">
        <td>${esc(r.formula)}</td>
        <td>${esc(r.crystal_system || "—")}</td>
        <td>${fmt(r.band_gap)}</td>
        <td>${fmt(r.formation_energy_per_atom, 3)}</td>
        <td>${fmt(r.density)}</td>
      </tr>`;
    })
    .join("");

  body.querySelectorAll("tr").forEach((tr, order) => {
    if (animate && !reduceMotion) {
      tr.style.animationDelay = `${order * 25}ms`;
      requestAnimationFrame(() => tr.classList.add("is-in"));
    } else {
      tr.classList.add("is-in");
    }
    tr.addEventListener("click", () => {
      state.selectedIndex = Number(tr.dataset.index);
      $("#lockTag").hidden = false;
      renderTable(false);
      renderAnalytic(true);
    });
  });

  const n = state.result.records.length;
  $("#recordRange").textContent = n ? `[01-${String(n).padStart(2, "0")}]` : "[00-00]";
  $("#filterTag").hidden = !state.binFilter;
}

function renderAnalytic(morph = false) {
  const stage = $("#analyticStage");
  if (!stage || !state.result) return;
  const rec = state.result.records[state.selectedIndex] || state.result.records[0];
  if (!rec) {
    stage.innerHTML = `<div class="stage-inner"><p style="padding:1rem;color:#5c5c5c">这里会显示选定材料的解析视图。</p></div>`;
    return;
  }
  $("#selectedLabel").textContent = `SELECTED: ${rec.formula}`;
  let html = "";
  if (state.analyticView === "lattice") html = renderLattice(rec.crystal_system);
  else if (state.analyticView === "formation") html = renderFormation(state.result.records, rec.formula);
  else html = renderBandgapStatus(rec, state.result.query);
  stage.innerHTML = html;
  if (morph && !reduceMotion) {
    const inner = stage.querySelector(".stage-inner");
    if (inner) {
      inner.style.animation = "none";
      // force reflow
      void inner.offsetWidth;
      inner.style.animation = "";
    }
  }
}

function setTelemetry(result) {
  const source = (result?.source || "STANDBY").toUpperCase();
  const latency = result?.total_ms ?? 0;
  const records = result?.records?.length ?? 0;
  $("#telemetry").textContent =
    `BAR 001 // STATUS_NORMAL // MAT-QUERY-SYSTEM v2.4 // SOURCE: ${source} // LATENCY: ${latency}ms // RECORDS: ${records} // 01 / 02 / 03 / 04`;
}

function setStatus(label) {
  $("#sysStatus .label").textContent = label;
}

function showBanner(lines) {
  const banner = $("#banner");
  if (!lines?.length) {
    banner.hidden = true;
    $("#bannerBody").innerHTML = "";
    return;
  }
  banner.hidden = false;
  $("#bannerBody").innerHTML = lines.map((l) => `<p>${esc(l)}</p>`).join("");
}

function renderResults(result, { animate = true } = {}) {
  state.result = result;
  state.selectedIndex = 0;
  state.binFilter = null;
  state.analyticView = "lattice";

  const offline = result.source === "fallback_cache" || !result.has_mp_key;
  setStatus(offline ? "OFFLINE CACHE" : "READY");
  $("#keywordField").textContent = keywordFromQuery(result.query);
  showBanner(result.banners || []);

  $("#summaryBlock").hidden = false;
  $("#summaryText").textContent = result.summary || "";

  $("#kpiRow").hidden = false;
  $("#workspace").hidden = false;

  $$(".ef-kpi").forEach((el) => {
    el.classList.remove("is-in");
    if (animate && !reduceMotion) requestAnimationFrame(() => el.classList.add("is-in"));
    else el.classList.add("is-in");
  });

  const stats = result.stats || {};
  const total = Number(stats.total_matched || 0);
  const sampled = Number(stats.sampled_count || 0);
  const mean = stats.band_gap_mean;
  const formula = stats.most_stable_formula || "—";
  const energy = stats.most_stable_formation_energy;

  rollNumber($('[data-roll="matches"]'), total, { duration: 200 });
  rollNumber($('[data-roll="mean"]'), mean == null ? "n/a" : Number(mean), {
    duration: 200,
    digits: 2,
    isText: mean == null,
  });
  rollNumber($('[data-roll="formula"]'), formula, { isText: true });

  const fill = total === 0 ? 0.08 : Math.min(1, Math.max(0.12, sampled / Math.max(total, 1)));
  $("#matchFill").style.setProperty("--p", String(fill));

  const badge = $("#stableBadge");
  if (energy == null) {
    badge.hidden = true;
  } else {
    badge.hidden = false;
    badge.textContent = `(${Number(energy).toFixed(3)} eV/atom)`;
  }

  const coords = [
    ["coord1", 1578, 342],
    ["coord2", 1840, 342],
    ["coord3", 2102, 342],
  ];
  coords.forEach(([id, x, y], i) => {
    $(`#${id}`).textContent = `X:${String(x + (result.records?.length || 0) * (i + 1)).padStart(4, "0")} Y:${String(y).padStart(4, "0")}`;
  });

  const q = result.query || {};
  if (q.band_gap_min != null || q.band_gap_max != null) {
    $("#filterPill").hidden = false;
    $("#filterRange").textContent = `${q.band_gap_min ?? "—"} - ${q.band_gap_max ?? "—"} eV`;
  } else {
    $("#filterPill").hidden = true;
  }

  $$("#viewCapsules .ef-capsule").forEach((btn) => {
    btn.classList.toggle("is-active", btn.dataset.view === state.analyticView);
  });
  $("#lockTag").hidden = false;

  renderChart();
  renderTable(animate);
  renderAnalytic(animate);
  setTelemetry(result);
}

async function runQuery() {
  const text = $("#queryInput").value.trim();
  if (!text) return;

  const scan = $("#scanline");
  const btn = $("#btnSearch");
  btn.classList.add("is-pressed");
  scan.classList.remove("is-active");
  void scan.offsetWidth;
  scan.classList.add("is-active");

  try {
    const res = await fetch("/api/query", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        text,
        allow_fallback_on_error: $("#allowFallback").checked,
      }),
    });
    if (!res.ok) throw new Error(`query failed: ${res.status}`);
    const data = await res.json();
    renderResults(data, { animate: true });
  } catch (err) {
    showBanner([`查询失败：${err.message || err}`]);
  } finally {
    btn.classList.remove("is-pressed");
    setTimeout(() => scan.classList.remove("is-active"), 400);
  }
}

async function downloadExport(kind) {
  if (!state.result) return;
  const res = await fetch(`/api/export/${kind}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      query: state.result.query,
      stats: state.result.stats,
      records: state.result.records,
    }),
  });
  if (!res.ok) return;
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = kind === "csv" ? "materials_query_results.csv" : "materials_query_results.json";
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

function resetAll() {
  state.result = null;
  state.binFilter = null;
  state.selectedIndex = 0;
  $("#queryInput").value = "";
  $("#summaryBlock").hidden = true;
  $("#kpiRow").hidden = true;
  $("#workspace").hidden = true;
  $("#lockTag").hidden = true;
  $("#filterTag").hidden = true;
  $("#filterPill").hidden = true;
  showBanner(["选择示例查询，或输入问题后点击搜索。未配置 MP_API_KEY 时使用离线演示数据。"]);
  setStatus("STANDBY");
  $("#keywordField").textContent = "KEYWORD: —";
  setTelemetry(null);
}

function wire() {
  const chips = $("#presetChips");
  chips.innerHTML = PRESETS.map(
    (p) => `<button type="button" title="${esc(p)}">${esc(p)}</button>`
  ).join("");
  chips.querySelectorAll("button").forEach((btn, i) => {
    btn.addEventListener("click", () => {
      $("#queryInput").value = PRESETS[i];
      runQuery();
    });
  });

  $("#btnSearch").addEventListener("click", runQuery);
  $("#queryInput").addEventListener("keydown", (e) => {
    if (e.key === "Enter") runQuery();
  });
  $("#btnReset").addEventListener("click", resetAll);
  $("#btnCsv").addEventListener("click", () => downloadExport("csv"));
  $("#btnJson").addEventListener("click", () => downloadExport("json"));

  $$("#chartToggle button").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.chartMode = btn.dataset.mode;
      $$("#chartToggle button").forEach((b) => b.classList.toggle("is-active", b === btn));
      renderChart();
    });
  });

  $$("#viewCapsules .ef-capsule").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.analyticView = btn.dataset.view;
      $$("#viewCapsules .ef-capsule").forEach((b) => b.classList.toggle("is-active", b === btn));
      renderAnalytic(true);
    });
  });

  const now = new Date();
  $("#buildDate").textContent = `${now.getFullYear()}.${String(now.getMonth() + 1).padStart(2, "0")}.${String(now.getDate()).padStart(2, "0")}`;
  showBanner(["选择示例查询，或输入问题后点击搜索。未配置 MP_API_KEY 时使用离线演示数据。"]);
  setTelemetry(null);
}

wire();
