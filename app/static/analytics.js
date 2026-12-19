/* Analytics 2.0 — tabbed inline SVG charts, tooltips, table toggles, URL-hash filters. */
(function () {
  "use strict";

  const TYPE_COLORS = {
    "General Trade": "#1d4ed8",
    "Mobile Specialist": "#0f766e",
    "Multi-Yard": "#b45309",
    "Premium Reseller": "#7c3aed",
  };

  const state = {
    tab: "overview",
    town: "",
    type: "",
    bdm: "",
    from_month: "",
    to_month: "",
    filtersReady: false,
    sortKey: "revenue_rs_in_view",
    sortDir: "desc",
    tableToggles: {},
  };

  const elContent = document.getElementById("analytics-content");
  const elCsv = document.getElementById("btn-export-csv");
  const elTown = document.getElementById("f-town");
  const elType = document.getElementById("f-type");
  const elBdm = document.getElementById("f-bdm");
  const elFrom = document.getElementById("f-from");
  const elTo = document.getElementById("f-to");

  const esc = (s) =>
    String(s ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");

  const sanitizeHashToken = (v) => String(v || "").replace(/[^a-zA-Z0-9 -]/g, "").trim();
  const encodeToken = (v) => sanitizeHashToken(v).replace(/ /g, "-");
  const decodeToken = (v, list) => {
    const clean = String(v || "").replace(/[^a-zA-Z0-9-]/g, "");
    if (!clean) return "";
    const exact = (list || []).find((x) => encodeToken(x) === clean || x === clean);
    return exact || "";
  };

  function inrCr(v) {
    return `Rs ${(Number(v || 0) / 1e7).toFixed(2)} Cr`;
  }
  function inrShort(v) {
    const n = Number(v || 0);
    if (n === 0) return "Rs 0";
    if (n >= 1e7) return `Rs ${(n / 1e7).toFixed(2)} Cr`;
    if (n >= 1e5) return `Rs ${(n / 1e5).toFixed(1)}L`;
    return `Rs ${Math.round(n).toLocaleString("en-IN")}`;
  }

  function readHash() {
    const raw = (window.location.hash || "").replace(/^#/, "");
    const parts = raw ? raw.split("&") : [];
    const map = {};
    parts.forEach((p) => {
      const [k, v] = p.split("=");
      if (k && v) map[k.replace(/[^a-zA-Z0-9-]/g, "")] = v.replace(/[^a-zA-Z0-9-]/g, "");
    });
    if (["overview", "outlets", "bdms", "quality"].includes(map.tab)) state.tab = map.tab;
    return map;
  }

  function writeHash() {
    const entries = [["tab", state.tab]];
    if (state.town) entries.push(["town", encodeToken(state.town)]);
    if (state.type) entries.push(["type", encodeToken(state.type)]);
    if (state.bdm) entries.push(["bdm", encodeToken(state.bdm)]);
    if (state.from_month) entries.push(["from", encodeToken(state.from_month)]);
    if (state.to_month) entries.push(["to", encodeToken(state.to_month)]);
    const h = "#" + entries.map(([k, v]) => `${k}=${v}`).join("&");
    if (window.location.hash !== h) history.replaceState(null, "", h);
  }

  function queryString() {
    const qs = new URLSearchParams();
    if (state.town) qs.set("town", state.town);
    if (state.type) qs.set("type", state.type);
    if (state.bdm) qs.set("bdm", state.bdm);
    if (state.from_month) qs.set("from_month", state.from_month);
    if (state.to_month) qs.set("to_month", state.to_month);
    return qs.toString();
  }

  function updateCsvAndTabs() {
    const q = queryString();
    elCsv.href = `/api/analytics/export.csv?tab=${encodeURIComponent(state.tab)}${q ? "&" + q : ""}`;
    document.querySelectorAll(".tab-btn").forEach((b) => {
      const active = b.getAttribute("data-tab") === state.tab;
      b.classList.toggle("active", active);
      b.setAttribute("aria-selected", active ? "true" : "false");
    });
  }

  function wireTooltips(root) {
    root.querySelectorAll("[data-tip]").forEach((el) => {
      const targetId = el.getAttribute("data-tip-target");
      const text = el.getAttribute("data-tip");
      const show = () => {
        const box = targetId ? document.getElementById(targetId) : null;
        if (box) box.textContent = text;
      };
      el.addEventListener("mouseenter", show);
      el.addEventListener("focus", show);
    });
  }

  function renderSparkSvg(vals, color) {
    if (!vals.length) return "";
    const maxV = Math.max(1, ...vals);
    const minV = Math.min(0, ...vals);
    const W = 120, H = 28, pad = 2;
    const pts = vals
      .map((v, i) => {
        const x = vals.length === 1 ? W / 2 : pad + (i / (vals.length - 1)) * (W - pad * 2);
        const y = H - pad - ((v - minV) / Math.max(1, maxV - minV)) * (H - pad * 2);
        return `${x.toFixed(1)},${y.toFixed(1)}`;
      })
      .join(" ");
    return `<svg viewBox="0 0 ${W} ${H}" width="100%" height="28" aria-hidden="true"><polyline fill="none" stroke="${color}" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round" points="${pts}"/></svg>`;
  }

  function renderTableToggleBtn(id, label) {
    const on = !!state.tableToggles[id];
    return `<button type="button" class="chip" data-toggle-table="${id}" aria-pressed="${on ? "true" : "false"}">${on ? "Chart view" : label || "Table view"}</button>`;
  }

  function renderOverview(d) {
    const k = d.kpis;
    const st = d.stacked_revenue_by_type;
    const revSeries = st.map((r) => r.total);
    const actSeries = st.map((r) => r.active_outlets);
    const unitSeries = st.map((r) => r.units);

    const kpiHtml = `
      <section class="kpi-grid-4" aria-label="Headline KPIs">
        <div class="card" style="margin:0;">
          <span class="kpi-label">Revenue in window</span>
          <div class="kpi-val" id="kpi-rev">${inrCr(k.total_revenue_rs)}</div>
          <div class="muted">${k.rev_mom_pct == null ? "—" : `${k.rev_mom_pct >= 0 ? "+" : ""}${k.rev_mom_pct}% MoM`}</div>
          ${renderSparkSvg(revSeries, "#1d4ed8")}
        </div>
        <div class="card" style="margin:0;">
          <span class="kpi-label">Active outlets (${esc(k.active_latest_month_label)})</span>
          <div class="kpi-val" id="kpi-act">${k.active_latest_month}</div>
          <div class="muted">${esc(k.active_first_month_label)}: ${k.active_first_month} (${k.active_change_pct == null ? "—" : `${k.active_change_pct}%`})</div>
          ${renderSparkSvg(actSeries, "#0f766e")}
        </div>
        <div class="card" style="margin:0;">
          <span class="kpi-label">Top 20% share (${k.top20_n} shops)</span>
          <div class="kpi-val">${k.top20_share_pct}%</div>
          <div class="muted">Top 10% (${k.top10_n}): ${k.top10_share_pct}%</div>
        </div>
        <div class="card" style="margin:0;">
          <span class="kpi-label">Units sold</span>
          <div class="kpi-val" id="kpi-units">${Number(k.units_total).toLocaleString("en-IN")}</div>
          <div class="muted">${k.billed_outlets} billed / ${k.total_outlets} outlets</div>
          ${renderSparkSvg(unitSeries, "#7c3aed")}
        </div>
      </section>`;

    const showStackTable = !!state.tableToggles.stack;
    let stackBody = "";
    if (showStackTable) {
      stackBody = `<div class="table-scroll" tabindex="0" role="region" aria-label="Revenue by month and type table">
        <table class="data-table"><thead><tr><th>Month</th><th>Total</th><th>Active</th>${d.types.map((t) => `<th>${esc(t)}</th>`).join("")}</tr></thead>
        <tbody>${st.map((r) => `<tr><td>${esc(r.month)}</td><td>${inrCr(r.total)}</td><td>${r.active_outlets}</td>${d.types.map((t) => `<td>${inrShort(r.by_type[t] || 0)}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
    } else {
      const W = 680, H = 260, pL = 58, pR = 16, pT = 18, pB = 34;
      const pw = W - pL - pR, ph = H - pT - pB;
      const maxT = Math.max(1, ...st.map((r) => r.total));
      const step = pw / Math.max(1, st.length);
      const bw = Math.min(68, step * 0.62);
      const bars = st
        .map((r, i) => {
          const cx = pL + step * (i + 0.5);
          let yCur = pT + ph;
          const segs = d.types
            .map((t) => {
              const v = Number(r.by_type[t] || 0);
              const h = (v / maxT) * ph;
              yCur -= h;
              if (h <= 0.5) return "";
              return `<rect x="${(cx - bw / 2).toFixed(1)}" y="${yCur.toFixed(1)}" width="${bw.toFixed(1)}" height="${h.toFixed(1)}" fill="${TYPE_COLORS[t] || "#475569"}" tabindex="0" data-tip-target="tip-stack" data-tip="${esc(r.month)} · ${esc(t)}: ${inrCr(v)} (total ${inrCr(r.total)}, ${r.active_outlets} active)"/>`;
            })
            .join("");
          return `${segs}<text x="${cx.toFixed(1)}" y="${H - 12}" text-anchor="middle" font-size="11" class="svg-axis-muted">${esc(r.month)}</text>`;
        })
        .join("");
      const ticks = [0, 0.5, 1].map((t) => {
        const y = pT + ph - ph * t;
        return `<line x1="${pL}" y1="${y.toFixed(1)}" x2="${W - pR}" y2="${y.toFixed(1)}" class="svg-grid-line" stroke-width="1"/>
                <text x="${pL - 6}" y="${(y + 4).toFixed(1)}" text-anchor="end" font-size="11" class="svg-axis-muted">${((maxT * t) / 1e7).toFixed(1)}Cr</text>`;
      }).join("");
      stackBody = `<div class="chart-wrap"><svg viewBox="0 0 ${W} ${H}" class="svg-chart" role="img" aria-label="Monthly revenue stacked by outlet type">${ticks}${bars}</svg></div>
        <div id="tip-stack" class="svg-tooltip" role="status">Hover or focus any bar segment for exact figures.</div>
        <p class="legend-note">${d.types.map((t) => `<span class="dot" style="background:${TYPE_COLORS[t] || "#475569"};"></span>${esc(t)} &nbsp;`).join("")}</p>`;
    }

    const showParetoTable = !!state.tableToggles.pareto;
    let paretoBody = "";
    if (showParetoTable) {
      paretoBody = `<div class="table-scroll" tabindex="0" role="region" aria-label="Pareto cumulative concentration table">
        <table class="data-table"><thead><tr><th>Outlet rank</th><th>% of billed outlets</th><th>Cumulative % revenue</th></tr></thead>
        <tbody>${d.pareto.map((p) => `<tr><td>${p.rank}</td><td>${p.outlet_pct}%</td><td>${p.revenue_pct}%</td></tr>`).join("")}</tbody></table></div>`;
    } else {
      const W = 680, H = 230, pL = 50, pR = 20, pT = 18, pB = 34;
      const pw = W - pL - pR, ph = H - pT - pB;
      const sx = (x) => pL + (x / 100) * pw;
      const sy = (y) => pT + ph - (y / 100) * ph;
      const linePts = d.pareto.map((p) => `${sx(p.outlet_pct).toFixed(1)},${sy(p.revenue_pct).toFixed(1)}`).join(" ");
      const dots = d.pareto.map((p) => `<circle cx="${sx(p.outlet_pct).toFixed(1)}" cy="${sy(p.revenue_pct).toFixed(1)}" r="4" fill="#2563eb" tabindex="0" data-tip-target="tip-pareto" data-tip="Top ${p.outlet_pct}% (${p.rank} outlets) = ${p.revenue_pct}% of revenue"/>`).join("");
      const ticks = [0, 25, 50, 75, 100].map((v) => `<line x1="${pL}" y1="${sy(v).toFixed(1)}" x2="${W - pR}" y2="${sy(v).toFixed(1)}" class="svg-grid-line" stroke-width="1"/><text x="${pL - 6}" y="${(sy(v) + 4).toFixed(1)}" text-anchor="end" font-size="11" class="svg-axis-muted">${v}%</text>`).join("");
      paretoBody = `<div class="chart-wrap"><svg viewBox="0 0 ${W} ${H}" class="svg-chart" role="img" aria-label="Pareto revenue concentration curve">${ticks}
        <line x1="${sx(0)}" y1="${sy(0)}" x2="${sx(100)}" y2="${sy(100)}" stroke="#94a3b8" stroke-dasharray="5 4" stroke-width="1.5"/>
        <polyline fill="none" stroke="#2563eb" stroke-width="2.5" points="${linePts}"/>${dots}
        <text x="${pL + pw / 2}" y="${H - 8}" text-anchor="middle" font-size="11" class="svg-axis-muted">% of billed outlets (ranked high → low)</text></svg></div>
        <div id="tip-pareto" class="svg-tooltip" role="status">Top 20% (${k.top20_n} billed shops) drive ${k.top20_share_pct}% of revenue.</div>`;
    }

    elContent.innerHTML = `${kpiHtml}
      <section class="card" aria-labelledby="h-stack">
        <div class="inline-wrap"><h2 id="h-stack" class="panel-title" style="margin:0;">Revenue by Month Stacked by Type</h2>${renderTableToggleBtn("stack")}</div>
        <p class="sowhat"><strong>So what:</strong> Active outlets fell sharply while total revenue held steadier — revenue concentrated into fewer larger shops.</p>
        ${stackBody}
        <p class="caveat"><strong>Data source &amp; caveat:</strong> Positive-unit rows from <code>data/clean/billing_clean.csv</code>. Billing only — no invoice-aging or receivables ledger.</p>
      </section>
      <section class="card" aria-labelledby="h-pareto">
        <div class="inline-wrap"><h2 id="h-pareto" class="panel-title" style="margin:0;">Pareto / Concentration Curve</h2>${renderTableToggleBtn("pareto")}</div>
        <p class="sowhat"><strong>So what:</strong> Protecting the top 20% of billing shops safeguards most of territory revenue.</p>
        ${paretoBody}
        <p class="caveat"><strong>Data source &amp; caveat:</strong> Computed from filtered positive-unit rows in <code>billing_clean.csv</code>.</p>
      </section>`;

    if (window.CC_UI) {
      window.CC_UI.animateCounter(document.getElementById("kpi-act"), k.active_latest_month, (v) => String(Math.round(v)));
      window.CC_UI.animateCounter(document.getElementById("kpi-units"), k.units_total, (v) => Math.round(v).toLocaleString("en-IN"));
    }
  }

  function renderOutlets(d) {
    const cNb = d.correlations.all_nonburst;
    const cRaw = d.correlations.all_raw;
    const cBill = d.correlations.billed_nonburst;
    const med = d.quadrant_medians;

    const showScatterTable = !!state.tableToggles.scatter;
    let scatterBody = "";
    if (showScatterTable) {
      scatterBody = `<div class="table-scroll" tabindex="0" role="region" aria-label="Outlets visits vs revenue table">
        <table class="data-table"><thead><tr><th>Outlet</th><th>Town</th><th>Type</th><th>Visits (90d, old log)</th><th>Revenue</th><th>Score</th></tr></thead>
        <tbody>${d.scatter.slice(0, 120).map((p) => `<tr><td><a href="/?outlet=${encodeURIComponent(p.outlet_code)}">${esc(p.outlet_code)}</a> ${esc(p.outlet_name)}</td><td>${esc(p.town)}</td><td>${esc(p.type)}</td><td>${p.visits_nonburst_90d}</td><td>${inrShort(p.total_value_6m)}</td><td>${p.priority_score.toFixed(1)}</td></tr>`).join("")}</tbody></table></div>
        <p class="muted">Showing first ${Math.min(120, d.scatter.length)} of ${d.scatter.length} outlets (use Export CSV for all rows).</p>`;
    } else {
      const W = 680, H = 290, pL = 62, pR = 18, pT = 18, pB = 42;
      const pw = W - pL - pR, ph = H - pT - pB;
      const maxX = Math.max(1, ...d.scatter.map((p) => p.visits_nonburst_90d));
      const maxY = Math.max(1, ...d.scatter.map((p) => p.total_value_6m));
      const sx = (x) => pL + (x / maxX) * pw;
      const sy = (y) => pT + ph - (y / maxY) * ph;
      const qx = sx(Math.min(maxX, med.visits_nonburst_median));
      const qy = sy(Math.min(maxY, med.value_median_rs));
      const dots = d.scatter
        .map((p) => {
          const col = p.total_value_6m === 0 ? "#64748b" : p.visits_nonburst_90d <= med.visits_nonburst_median && p.total_value_6m >= med.value_median_rs ? "#b91c1c" : "#2563eb";
          return `<a href="/?outlet=${encodeURIComponent(p.outlet_code)}" aria-label="${esc(p.outlet_code)} ${esc(p.outlet_name)}: ${p.visits_nonburst_90d} visits, ${inrCr(p.total_value_6m)}">
            <circle cx="${sx(p.visits_nonburst_90d).toFixed(1)}" cy="${sy(p.total_value_6m).toFixed(1)}" r="3.6" fill="${col}" fill-opacity="0.72" tabindex="0" data-tip-target="tip-scatter" data-tip="${esc(p.outlet_code)} ${esc(p.outlet_name)} (${esc(p.town)}): ${p.visits_nonburst_90d} non-burst visits (old log), ${inrCr(p.total_value_6m)} — click to open"/>
          </a>`;
        })
        .join("");
      const ticks = [0, 0.5, 1].map((t) => `<line x1="${pL}" y1="${sy(maxY * t).toFixed(1)}" x2="${W - pR}" y2="${sy(maxY * t).toFixed(1)}" class="svg-grid-line" stroke-width="1"/><text x="${pL - 6}" y="${(sy(maxY * t) + 4).toFixed(1)}" text-anchor="end" font-size="11" class="svg-axis-muted">${(maxY * t / 1e7).toFixed(1)}Cr</text>`).join("");
      scatterBody = `<div class="chart-wrap"><svg viewBox="0 0 ${W} ${H}" class="svg-chart" role="img" aria-label="Visits versus revenue quadrant scatter chart">${ticks}
        <line x1="${qx.toFixed(1)}" y1="${pT}" x2="${qx.toFixed(1)}" y2="${pT + ph}" stroke="#d97706" stroke-dasharray="4 4" stroke-width="1.5"/>
        <line x1="${pL}" y1="${qy.toFixed(1)}" x2="${W - pR}" y2="${qy.toFixed(1)}" stroke="#d97706" stroke-dasharray="4 4" stroke-width="1.5"/>
        ${dots}
        <text x="${pL + pw / 2}" y="${H - 6}" text-anchor="middle" font-size="11" class="svg-axis-ink">Non-burst visits (90d, old log (not verified))</text></svg></div>
        <div id="tip-scatter" class="svg-tooltip" role="status">Hover, focus, or click any dot to inspect and jump to the outlet brief. Red = above-median value, below-median visits.</div>`;
    }

    const ret = d.retention;
    const showRetTable = !!state.tableToggles.retention;
    let retBody = "";
    if (showRetTable) {
      retBody = `<div class="table-scroll" tabindex="0" role="region" aria-label="Cohort retention table">
        <table class="data-table"><thead><tr><th>Month</th><th>Retained shops</th><th>% of ${esc(ret.cohort_month)} cohort (${ret.cohort_size})</th></tr></thead>
        <tbody>${ret.series.map((s) => `<tr><td>${esc(s.month)}</td><td>${s.retained_count}</td><td>${s.retained_pct}%</td></tr>`).join("")}</tbody></table></div>`;
    } else {
      const W = 680, H = 220, pL = 50, pR = 20, pT = 18, pB = 34;
      const pw = W - pL - pR, ph = H - pT - pB;
      const step = ret.series.length > 1 ? pw / (ret.series.length - 1) : 0;
      const pts = ret.series.map((s, i) => `${(pL + step * i).toFixed(1)},${(pT + ph - (s.retained_pct / 100) * ph).toFixed(1)}`).join(" ");
      const dots = ret.series.map((s, i) => {
        const cx = pL + step * i;
        const cy = pT + ph - (s.retained_pct / 100) * ph;
        return `<circle cx="${cx.toFixed(1)}" cy="${cy.toFixed(1)}" r="5" fill="#0f766e" tabindex="0" data-tip-target="tip-ret" data-tip="${esc(s.month)}: ${s.retained_count}/${ret.cohort_size} (${s.retained_pct}%) of ${esc(ret.cohort_month)} cohort still billing"/>
                <text x="${cx.toFixed(1)}" y="${H - 12}" text-anchor="middle" font-size="11" class="svg-axis-muted">${esc(s.month)}</text>`;
      }).join("");
      const ticks = [0, 50, 100].map((v) => `<line x1="${pL}" y1="${(pT + ph - (v / 100) * ph).toFixed(1)}" x2="${W - pR}" y2="${(pT + ph - (v / 100) * ph).toFixed(1)}" class="svg-grid-line" stroke-width="1"/><text x="${pL - 6}" y="${(pT + ph - (v / 100) * ph + 4).toFixed(1)}" text-anchor="end" font-size="11" class="svg-axis-muted">${v}%</text>`).join("");
      retBody = `<div class="chart-wrap"><svg viewBox="0 0 ${W} ${H}" class="svg-chart" role="img" aria-label="Retention curve of first-month billing cohort">${ticks}<polyline fill="none" stroke="#0f766e" stroke-width="3" points="${pts}"/>${dots}</svg></div>
        <div id="tip-ret" class="svg-tooltip" role="status">Cohort: ${ret.cohort_size} outlets active in ${esc(ret.cohort_month)}.</div>`;
    }

    elContent.innerHTML = `
      <section class="card" aria-labelledby="h-qscatter">
        <div class="inline-wrap"><h2 id="h-qscatter" class="panel-title" style="margin:0;">Visits vs Value Quadrant Scatter <span class="pill pill-amber">old log (not verified)</span></h2>${renderTableToggleBtn("scatter")}</div>
        <p class="sowhat"><strong>So what:</strong> Visit effort shows ~0 correlation with revenue — coaching should steer time toward under-covered high-value shops.</p>
        <div class="corr-strip">
          <span class="pill pill-slate">All ${cNb.n} (excl. bursts): r = ${cNb.pearson_r.toFixed(4)}, rho = ${cNb.spearman_rho.toFixed(4)}</span>
          <span class="pill pill-slate">All ${cRaw.n} (raw): r = ${cRaw.pearson_r.toFixed(4)}, rho = ${cRaw.spearman_rho.toFixed(4)}</span>
          <span class="pill pill-slate">Billed ${cBill.n} (excl. bursts): r = ${cBill.pearson_r.toFixed(4)}, rho = ${cBill.spearman_rho.toFixed(4)}</span>
        </div>
        ${scatterBody}
        <p class="caveat"><strong>Data source &amp; caveat:</strong> <code>outlet_features.csv</code> + <code>billing_clean.csv</code>. Dashed crosshair marks billed-outlet medians (${med.visits_nonburst_median} visits, ${inrShort(med.value_median_rs)}). Historical visits are old log (not verified).</p>
      </section>
      <section class="card" aria-labelledby="h-ret">
        <div class="inline-wrap"><h2 id="h-ret" class="panel-title" style="margin:0;">Cohort Retention (${esc(ret.cohort_month)} Billing Cohort)</h2>${renderTableToggleBtn("retention")}</div>
        <p class="sowhat"><strong>So what:</strong> Early re-engagement matters — shops that drop off rarely return without an active counter conversation.</p>
        ${retBody}
        <p class="caveat"><strong>Data source &amp; caveat:</strong> Positive-unit billing rows in <code>billing_clean.csv</code>; measures same-outlet repeat billing from the first month in the selected window.</p>
      </section>`;
  }

  function renderBdms(d) {
    const key = state.sortKey;
    const dir = state.sortDir === "asc" ? 1 : -1;
    const rows = [...d.scorecard].sort((a, b) => {
      const av = a[key], bv = b[key];
      if (typeof av === "string") return av.localeCompare(bv) * dir;
      return (Number(av || 0) - Number(bv || 0)) * dir;
    });
    const maxRev = Math.max(1, ...rows.map((r) => r.revenue_rs_in_view));
    const sortHdr = (k, lbl) => `<th aria-sort="${state.sortKey === k ? (state.sortDir === "asc" ? "ascending" : "descending") : "none"}"><button type="button" class="sort-btn" data-sort="${k}">${lbl}${state.sortKey === k ? (state.sortDir === "asc" ? " ↑" : " ↓") : ""}</button></th>`;

    const hm = d.heatmap;
    const showHmTable = !!state.tableToggles.heatmap;
    let hmBody = "";
    if (showHmTable) {
      hmBody = `<div class="table-scroll" tabindex="0" role="region" aria-label="Weekday by hour visit counts table">
        <table class="data-table"><thead><tr><th>Day</th>${hm.hours.map((h) => `<th>${h}h</th>`).join("")}</tr></thead>
        <tbody>${hm.weekdays.map((wd, wi) => `<tr><th>${wd}</th>${hm.grid[wi].map((v) => `<td>${v}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
    } else {
      const cw = 22, ch = 22, pL = 40, pT = 18;
      const W = pL + 24 * cw + 8, H = pT + 7 * ch + 22;
      const maxC = Math.max(1, hm.max_cell);
      const cells = hm.weekdays
        .map((wd, wi) => {
          const rowCells = hm.grid[wi]
            .map((v, hi) => {
              const op = v === 0 ? 0.08 : 0.18 + 0.82 * (v / maxC);
              const fill = v === 0 ? "#94a3b8" : "#2563eb";
              return `<rect x="${pL + hi * cw}" y="${pT + wi * ch}" width="${cw - 2}" height="${ch - 2}" rx="3" fill="${fill}" fill-opacity="${op.toFixed(2)}" tabindex="0" data-tip-target="tip-hm" data-tip="${wd} ${String(hi).padStart(2, "0")}:00 — ${v} logged visit(s) (old log (not verified))"/>`;
            })
            .join("");
          return `<text x="${pL - 6}" y="${pT + wi * ch + 14}" text-anchor="end" font-size="11" class="svg-axis-muted">${wd}</text>${rowCells}`;
        })
        .join("");
      const xLbls = [0, 6, 9, 12, 15, 18, 21, 23].map((h) => `<text x="${pL + h * cw + cw / 2 - 1}" y="${H - 6}" text-anchor="middle" font-size="10" class="svg-axis-muted">${h}h</text>`).join("");
      hmBody = `<div class="chart-wrap"><svg viewBox="0 0 ${W} ${H}" class="svg-chart" role="img" aria-label="Weekday by hour heatmap of old visit log">${cells}${xLbls}</svg></div>
        <div id="tip-hm" class="svg-tooltip" role="status">${hm.total_rows} historical visit rows plotted (old log (not verified)). Hover or focus a cell for exact counts.</div>`;
    }

    elContent.innerHTML = `
      <section class="card" aria-labelledby="h-sc">
        <h2 id="h-sc" class="panel-title">BDM Coaching Scorecard <span class="pill pill-amber">old log (not verified)</span></h2>
        <p class="sowhat"><strong>So what:</strong> Use coverage and logging patterns to plan ride-alongs and coaching — not as accusations against reps.</p>
        <div class="table-scroll" tabindex="0" role="region" aria-label="Sortable BDM scorecard table">
          <table class="data-table">
            <thead><tr>
              ${sortHdr("bdm_name", "BDM")}
              ${sortHdr("revenue_rs_in_view", "Revenue")}
              ${sortHdr("active_outlets_in_view", "Active")}
              ${sortHdr("top20_visited_ge4_pct", "Top-20 ≥4x")}
              ${sortHdr("exact_00_checkin_pct", ":00 spike")}
              ${sortHdr("blank_duration_pct", "Blank dur")}
              ${sortHdr("closed_ge20m_pct", "Closed ≥20m")}
            </tr></thead>
            <tbody>${rows
              .map(
                (r) => `<tr>
                  <td><strong>${esc(r.bdm_name)}</strong><br><span class="muted">${esc(r.bdm_code)} · ${esc(r.territory)}</span></td>
                  <td>${inrCr(r.revenue_rs_in_view)}<span class="inline-bar-track"><span class="inline-bar-fill" style="width:${Math.round((r.revenue_rs_in_view / maxRev) * 100)}%;"></span></span></td>
                  <td>${r.active_outlets_in_view}/${r.outlets_in_view}</td>
                  <td>${r.top20_visited_ge4_pct.toFixed(1)}%</td>
                  <td>${r.exact_00_checkin_pct.toFixed(1)}%</td>
                  <td>${r.blank_duration_pct.toFixed(1)}%</td>
                  <td>${r.closed_ge20m_pct.toFixed(1)}%</td>
                </tr>`
              )
              .join("")}</tbody>
          </table>
        </div>
        <p class="caveat"><strong>Data source &amp; caveat:</strong> Revenue/active counts from <code>billing_clean.csv</code>; visit indicators from <code>bdm_quality.csv</code> (old log (not verified), May–Jul 2026). Flags are for coaching, not accusation.</p>
      </section>
      <section class="card" aria-labelledby="h-hm">
        <div class="inline-wrap"><h2 id="h-hm" class="panel-title" style="margin:0;">Weekday × Hour Heatmap <span class="pill pill-amber">old log (not verified)</span></h2>${renderTableToggleBtn("heatmap")}</div>
        <p class="sowhat"><strong>So what:</strong> Spots off-hour or Sunday logging bursts to discuss during coaching check-ins.</p>
        ${hmBody}
        <p class="caveat"><strong>Data source &amp; caveat:</strong> <code>data/clean/visits_clean.csv</code> (old log (not verified)). Filter by BDM above to inspect a single territory.</p>
      </section>`;
  }

  function renderHBar(items, color) {
    const maxV = Math.max(1, ...items.map((x) => x.count));
    return items
      .map(
        (it) => `<div class="hbar-row">
          <div class="hbar-label"><span>${esc(it.status)}</span><strong>${it.count}</strong></div>
          <div class="hbar-track"><div class="hbar-fill" style="width:${Math.round((it.count / maxV) * 100)}%;background:${color};"></div></div>
        </div>`
      )
      .join("");
  }

  function renderQuality(d) {
    const dr = d.duration_reliability;
    const dup = d.open_duplicates;
    const app = d.app_visits_summary;

    elContent.innerHTML = `
      <section class="kpi-grid-4" aria-label="Data trust metrics">
        <div class="card" style="margin:0;">
          <span class="kpi-label">Closed/unavail ≥20m (old log)</span>
          <div class="kpi-val">${dr.closed_ge20m_pct}%</div>
          <div class="muted">${dr.closed_ge20m} / ${dr.closed_total} rows</div>
        </div>
        <div class="card" style="margin:0;">
          <span class="kpi-label">Other visits ≥20m (old log)</span>
          <div class="kpi-val">${dr.other_ge20m_pct}%</div>
          <div class="muted">${dr.other_ge20m} / ${dr.other_total} rows</div>
        </div>
        <div class="card" style="margin:0;">
          <span class="kpi-label">Open duplicate pairs</span>
          <div class="kpi-val">${dup.pair_count}</div>
          <div class="muted">${dup.outlet_count} outlets kept separate</div>
        </div>
        <div class="card" style="margin:0;">
          <span class="kpi-label">App-saved visits (live)</span>
          <div class="kpi-val">${app.total_visits}</div>
          <div class="muted">Excludes DEMO events</div>
        </div>
      </section>
      <section class="card">
        <h2 class="panel-title">App Trust &amp; Follow-Through <span class="pill pill-green">App-saved only</span></h2>
        <p class="sowhat"><strong>So what:</strong> App-computed durations and honest check-in labels replace guessed numbers with verifiable coaching facts.</p>
        ${
          app.total_visits === 0
            ? `<div class="banner banner-slate" style="margin:0;">No app-saved visits match the current filters yet. Save visits in the BDM App to populate this panel (DEMO replay events are excluded).</div>`
            : `<div class="analytics-two">
                 <div><p class="section-label">Check-in status mix</p>${renderHBar(app.checkin_counts, "#166534")}</div>
                 <div><p class="section-label">Promise follow-through (${app.promise_not_recorded} without prior chip)</p>${renderHBar(app.promise_counts, "#2563eb")}</div>
               </div>`
        }
        <p class="caveat"><strong>Data source &amp; caveat:</strong> SQLite <code>new_visits</code> only — completely separate from the old log (not verified).</p>
      </section>
      <section class="card">
        <h2 class="panel-title">Open Duplicate / Nearby Pairs (${dup.pair_count} pairs)</h2>
        <p class="sowhat"><strong>So what:</strong> Records are flagged, never merged — Finance must confirm split billing codes before retiring any ID.</p>
        <div class="table-scroll" tabindex="0" role="region" aria-label="Open duplicate pairs table">
          <table class="data-table"><thead><tr><th>Pair</th><th>Town</th><th>Distance</th><th>Rule</th></tr></thead>
          <tbody>${dup.pairs.map((p) => `<tr><td><strong>${esc(p.pair)}</strong></td><td>${esc(p.town)}</td><td>${esc(p.distance_m)}</td><td>${esc(p.pair_type)}</td></tr>`).join("")}</tbody></table>
        </div>
        <p class="caveat"><strong>Data source &amp; caveat:</strong> <code>shared_wall_pairs.csv</code> plus no-coordinate name+phone pair <code>OA0329 / OA0801</code>. Check-in confirms by outlet name/code, never owner name.</p>
      </section>`;
  }

  function bindDynamicHandlers() {
    elContent.querySelectorAll("[data-toggle-table]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const id = btn.getAttribute("data-toggle-table");
        state.tableToggles[id] = !state.tableToggles[id];
        loadTab();
      });
    });
    elContent.querySelectorAll("[data-sort]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const k = btn.getAttribute("data-sort");
        if (state.sortKey === k) state.sortDir = state.sortDir === "asc" ? "desc" : "asc";
        else {
          state.sortKey = k;
          state.sortDir = k === "bdm_name" ? "asc" : "desc";
        }
        loadTab();
      });
    });
    wireTooltips(elContent);
  }

  async function initFilters(hashMap) {
    const res = await fetch("/api/analytics/overview");
    if (!res.ok) throw new Error("filters failed");
    const data = await res.json();
    const af = data.available_filters;
    af.towns.forEach((t) => {
      const o = document.createElement("option");
      o.value = t;
      o.textContent = t;
      elTown.appendChild(o);
    });
    af.types.forEach((t) => {
      const o = document.createElement("option");
      o.value = t;
      o.textContent = t;
      elType.appendChild(o);
    });
    af.bdms.forEach((b) => {
      const o = document.createElement("option");
      o.value = b.bdm_code;
      o.textContent = `${b.bdm_name} (${b.bdm_code})`;
      elBdm.appendChild(o);
    });
    af.months.forEach((m) => {
      const o1 = document.createElement("option");
      o1.value = m;
      o1.textContent = m;
      elFrom.appendChild(o1);
      const o2 = document.createElement("option");
      o2.value = m;
      o2.textContent = m;
      elTo.appendChild(o2);
    });

    state.town = decodeToken(hashMap.town, af.towns);
    state.type = decodeToken(hashMap.type, af.types);
    state.bdm = decodeToken(hashMap.bdm, af.bdms.map((b) => b.bdm_code));
    state.from_month = decodeToken(hashMap.from, af.months) || af.months[0] || "";
    state.to_month = decodeToken(hashMap.to, af.months) || af.months[af.months.length - 1] || "";

    elTown.value = state.town;
    elType.value = state.type;
    elBdm.value = state.bdm;
    elFrom.value = state.from_month;
    elTo.value = state.to_month;
    state.filtersReady = true;
  }

  async function loadTab() {
    updateCsvAndTabs();
    writeHash();
    elContent.innerHTML = `<div class="card skeleton-card"><div class="skel skel-lg"></div><div class="skel"></div><div class="skel skel-sm"></div></div>`;
    const q = queryString();
    const url = `/api/analytics/${state.tab}${q ? "?" + q : ""}`;
    try {
      const res = await fetch(url);
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const d = await res.json();
      if (state.tab === "overview") renderOverview(d);
      else if (state.tab === "outlets") renderOutlets(d);
      else if (state.tab === "bdms") renderBdms(d);
      else renderQuality(d);
      bindDynamicHandlers();
    } catch {
      elContent.innerHTML = `<div class="card"><p class="banner banner-red" style="margin:0;">Could not load analytics view.</p></div>`;
    }
  }

  document.querySelectorAll(".tab-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.tab = btn.getAttribute("data-tab");
      loadTab();
    });
  });

  [
    [elTown, "town"],
    [elType, "type"],
    [elBdm, "bdm"],
    [elFrom, "from_month"],
    [elTo, "to_month"],
  ].forEach(([el, key]) => {
    el.addEventListener("change", () => {
      state[key] = el.value;
      if (state.from_month && state.to_month && state.from_month > state.to_month) {
        if (key === "from_month") {
          state.to_month = state.from_month;
          elTo.value = state.to_month;
        } else {
          state.from_month = state.to_month;
          elFrom.value = state.from_month;
        }
      }
      loadTab();
    });
  });

  const hashMap = readHash();
  initFilters(hashMap)
    .then(loadTab)
    .catch(() => {
      elContent.innerHTML = `<div class="card"><p class="banner banner-red" style="margin:0;">Could not load analytics filters.</p></div>`;
    });
})();
