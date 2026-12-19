/* KadaiPulse Analytics — editorial inline SVG charts, single accent + warm greys,
 * direct labels, plain-language tooltips, table-view toggles, URL-hash filters.
 */
(function () {
  "use strict";

  const TYPE_COLORS = {
    "General Trade": "var(--chart-1)",
    "Mobile Specialist": "var(--chart-2)",
    "Multi-Yard": "var(--chart-3)",
    "Premium Reseller": "var(--chart-4)",
  };

  const state = {
    tab: "overview",
    town: "",
    type: "",
    bdm: "",
    from_month: "",
    to_month: "",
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
  const elActiveChips = document.getElementById("active-filter-chips");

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
    return (list || []).find((x) => encodeToken(x) === clean || x === clean) || "";
  };

  const inrCr = (v) => `Rs ${(Number(v || 0) / 1e7).toFixed(2)} Cr`;
  function inrShort(v) {
    const n = Number(v || 0);
    if (n === 0) return "Rs 0";
    if (n >= 1e7) return `Rs ${(n / 1e7).toFixed(2)} Cr`;
    if (n >= 1e5) return `Rs ${(n / 1e5).toFixed(1)}L`;
    return `Rs ${Math.round(n).toLocaleString("en-IN")}`;
  }

  function readHash() {
    const raw = (window.location.hash || "").replace(/^#/, "");
    const map = {};
    (raw ? raw.split("&") : []).forEach((p) => {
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
    if (elActiveChips) {
      const parts = [];
      if (state.town) parts.push(state.town);
      if (state.type) parts.push(state.type);
      if (state.bdm) parts.push(state.bdm);
      if (!parts.length) parts.push("All shops");
      if (state.from_month && state.to_month) parts.push(`${state.from_month} to ${state.to_month}`);
      elActiveChips.textContent = parts.join(" · ");
    }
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

  function renderSparkSvg(vals, highlightLast = true) {
    if (!vals.length) return "";
    const maxV = Math.max(1, ...vals);
    const minV = Math.min(0, ...vals);
    const W = 140, H = 30, pad = 3;
    const pts = vals
      .map((v, i) => {
        const x = vals.length === 1 ? W / 2 : pad + (i / (vals.length - 1)) * (W - pad * 2);
        const y = H - pad - ((v - minV) / Math.max(1, maxV - minV)) * (H - pad * 2);
        return `${x.toFixed(1)},${y.toFixed(1)}`;
      })
      .join(" ");
    const lx = vals.length === 1 ? W / 2 : W - pad;
    const ly = H - pad - ((vals[vals.length - 1] - minV) / Math.max(1, maxV - minV)) * (H - pad * 2);
    return `<div class="kp-spark-gap"><svg viewBox="0 0 ${W} ${H}" width="100%" height="30" aria-hidden="true">
      <polyline fill="none" stroke="var(--kp-muted)" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" points="${pts}"/>
      ${highlightLast ? `<circle cx="${lx.toFixed(1)}" cy="${ly.toFixed(1)}" r="3.2" fill="var(--kp-accent)"/>` : ""}
    </svg></div>`;
  }

  function renderTableToggleBtn(id) {
    const on = !!state.tableToggles[id];
    return `<button type="button" class="kp-btn-quiet" data-toggle-table="${id}" aria-pressed="${on ? "true" : "false"}">${on ? "Chart view" : "Table view"}</button>`;
  }

  function renderOverview(d) {
    const k = d.kpis;
    const st = d.stacked_revenue_by_type;
    const revSeries = st.map((r) => r.total);
    const actSeries = st.map((r) => r.active_outlets);
    const unitSeries = st.map((r) => r.units);
    const chgTxt = k.active_change_pct == null ? "" : ` (${k.active_change_pct}%)`;

    const headline = `<p class="kp-hero-sentence">Active shops moved from <strong>${k.active_first_month}</strong> (${esc(k.active_first_month_label)}) to <strong>${k.active_latest_month}</strong> (${esc(k.active_latest_month_label)})${chgTxt}, while <strong>${k.top20_share_pct}%</strong> of revenue concentrated in the top 20%.</p>`;

    const kpiHtml = `
      <section class="kpi-grid-4" aria-label="Headline numbers">
        <div class="card" style="margin:0;">
          <span class="kpi-label">Revenue in window</span>
          <div class="kpi-val tabular" id="kpi-rev" style="color:var(--accent-ink);">${inrCr(k.total_revenue_rs)}</div>
          <div class="muted tabular">${k.rev_mom_pct == null ? "—" : `${k.rev_mom_pct >= 0 ? "+" : ""}${k.rev_mom_pct}% vs prev month`}</div>
          ${renderSparkSvg(revSeries)}
        </div>
        <div class="card" style="margin:0;">
          <span class="kpi-label">Active shops (${esc(k.active_latest_month_label)})</span>
          <div class="kpi-val tabular" id="kpi-act">${k.active_latest_month}</div>
          <div class="muted tabular">${esc(k.active_first_month_label)}: ${k.active_first_month}${chgTxt}</div>
          ${renderSparkSvg(actSeries)}
        </div>
        <div class="card" style="margin:0;">
          <span class="kpi-label">Top 20% share (${k.top20_n} shops)</span>
          <div class="kpi-val tabular">${k.top20_share_pct}%</div>
          <div class="muted tabular">Top 10% (${k.top10_n}): ${k.top10_share_pct}%</div>
          ${renderSparkSvg(st.map((r) => r.total / Math.max(1, r.active_outlets)), false)}
        </div>
        <div class="card" style="margin:0;">
          <span class="kpi-label">Units billed</span>
          <div class="kpi-val tabular" id="kpi-units">${Number(k.units_total).toLocaleString("en-IN")}</div>
          <div class="muted tabular">${k.billed_outlets} billed of ${k.total_outlets} shops</div>
          ${renderSparkSvg(unitSeries)}
        </div>
      </section>`;

    const showStackTable = !!state.tableToggles.stack;
    let stackBody = "";
    if (showStackTable) {
      stackBody = `<div class="table-scroll" tabindex="0" role="region" aria-label="Revenue by month and type table">
        <table class="data-table"><thead><tr><th>Month</th><th>Total</th><th>Active</th>${d.types.map((t) => `<th>${esc(t)}</th>`).join("")}</tr></thead>
        <tbody>${st.map((r) => `<tr><td>${esc(r.month)}</td><td class="tabular">${inrCr(r.total)}</td><td class="tabular">${r.active_outlets}</td>${d.types.map((t) => `<td class="tabular">${inrShort(r.by_type[t] || 0)}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
    } else {
      const W = 680, H = 290, pL = 58, pR = 18, pT = 34, pB = 34;
      const pw = W - pL - pR, ph = H - pT - pB;
      const rawMax = Math.max(1, ...st.map((r) => r.total));
      // Add headroom so direct total labels sit ABOVE the top gridline without crossing it
      const maxT = Math.ceil((rawMax / 1e7) / 10) * 10 * 1e7;
      const step = pw / Math.max(1, st.length);
      const bw = Math.min(68, step * 0.56);
      const gap = 2;
      const bars = st
        .map((r, i) => {
          const cx = pL + step * (i + 0.5);
          let yCur = pT + ph;
          const isLast = i === st.length - 1;
          const nonZero = d.types.filter((t) => Number(r.by_type[t] || 0) > 0);
          const totalGap = Math.max(0, nonZero.length - 1) * gap;
          const availH = Math.max(1, ph - totalGap);
          const segs = nonZero
            .map((t, ti) => {
              const v = Number(r.by_type[t] || 0);
              const h = Math.max(2, (v / maxT) * availH);
              yCur -= h;
              const fill = TYPE_COLORS[t] || "var(--chart-3)";
              const rectY = yCur;
              yCur -= gap;
              return `<rect x="${(cx - bw / 2).toFixed(1)}" y="${rectY.toFixed(1)}" width="${bw.toFixed(1)}" height="${h.toFixed(1)}" fill="${fill}" stroke="var(--surface)" stroke-width="0.5" tabindex="0" data-tip-target="tip-stack" data-tip="${esc(r.month)} · ${esc(t)}: ${inrCr(v)} (month total ${inrCr(r.total)}, ${r.active_outlets} active)"/>`;
            })
            .join("");
          const topY = Math.min(yCur, pT + ph - (r.total / maxT) * ph) - 6;
          return `${segs}
            <text x="${cx.toFixed(1)}" y="${Math.max(14, topY).toFixed(1)}" text-anchor="middle" font-size="11" font-weight="${isLast ? "700" : "600"}" class="svg-axis-ink">${(r.total / 1e7).toFixed(1)}Cr</text>
            <text x="${cx.toFixed(1)}" y="${H - 12}" text-anchor="middle" font-size="11" class="svg-axis-muted">${esc(r.month)}</text>`;
        })
        .join("");
      const ticks = [0, 0.5, 1].map((t) => {
        const y = pT + ph - ph * t;
        const lbl = `${((maxT * t) / 1e7).toFixed(0)}Cr`;
        return `<line x1="${pL}" y1="${y.toFixed(1)}" x2="${W - pR}" y2="${y.toFixed(1)}" class="svg-grid-line" stroke-width="1"/>
                <text x="${pL - 8}" y="${(y + 4).toFixed(1)}" text-anchor="end" font-size="11" class="svg-axis-muted">${lbl}</text>`;
      }).join("");
      const legend = `<div class="kp-chart-legend" aria-label="Outlet type legend">${d.types.map((t) => `<span><span class="kp-swatch" style="background:${TYPE_COLORS[t] || "var(--chart-3)"};"></span>${esc(t)}</span>`).join("")}</div>`;
      stackBody = `<div class="chart-wrap"><svg viewBox="0 0 ${W} ${H}" class="svg-chart" role="img" aria-label="Monthly revenue stacked by outlet type">${ticks}${bars}</svg></div>
        ${legend}
        <div id="tip-stack" class="svg-tooltip" role="status">Hover or focus any segment for its exact value. Adjacent segments use a 2px gap.</div>`;
    }

    const showParetoTable = !!state.tableToggles.pareto;
    let paretoBody = "";
    if (showParetoTable) {
      paretoBody = `<div class="table-scroll" tabindex="0" role="region" aria-label="Pareto cumulative concentration table">
        <table class="data-table"><thead><tr><th>Outlet rank</th><th>% of billed shops</th><th>Cumulative % revenue</th></tr></thead>
        <tbody>${d.pareto.map((p) => `<tr><td class="tabular">${p.rank}</td><td class="tabular">${p.outlet_pct}%</td><td class="tabular">${p.revenue_pct}%</td></tr>`).join("")}</tbody></table></div>`;
    } else {
      const W = 680, H = 230, pL = 50, pR = 24, pT = 22, pB = 34;
      const pw = W - pL - pR, ph = H - pT - pB;
      const sx = (x) => pL + (x / 100) * pw;
      const sy = (y) => pT + ph - (y / 100) * ph;
      const linePts = d.pareto.map((p) => `${sx(p.outlet_pct).toFixed(1)},${sy(p.revenue_pct).toFixed(1)}`).join(" ");
      const p20 = d.pareto.find((p) => p.outlet_pct >= 19.5 && p.outlet_pct <= 20.5) || { outlet_pct: 20, revenue_pct: k.top20_share_pct };
      const dots = d.pareto.map((p) => `<circle cx="${sx(p.outlet_pct).toFixed(1)}" cy="${sy(p.revenue_pct).toFixed(1)}" r="3.6" fill="var(--kp-muted)" tabindex="0" data-tip-target="tip-pareto" data-tip="Top ${p.outlet_pct}% (${p.rank} outlets) = ${p.revenue_pct}% of revenue"/>`).join("");
      const ticks = [0, 50, 100].map((v) => `<line x1="${pL}" y1="${sy(v).toFixed(1)}" x2="${W - pR}" y2="${sy(v).toFixed(1)}" class="svg-grid-line" stroke-width="1"/><text x="${pL - 6}" y="${(sy(v) + 4).toFixed(1)}" text-anchor="end" font-size="11" class="svg-axis-muted">${v}%</text>`).join("");
      paretoBody = `<div class="chart-wrap"><svg viewBox="0 0 ${W} ${H}" class="svg-chart" role="img" aria-label="Pareto revenue concentration curve">${ticks}
        <line x1="${sx(0)}" y1="${sy(0)}" x2="${sx(100)}" y2="${sy(100)}" class="svg-grid-line" stroke-dasharray="5 4" stroke-width="1.5"/>
        <polyline fill="none" stroke="var(--kp-muted)" stroke-width="2.2" points="${linePts}"/>${dots}
        <circle cx="${sx(p20.outlet_pct).toFixed(1)}" cy="${sy(k.top20_share_pct).toFixed(1)}" r="6" fill="var(--kp-accent)"/>
        <text x="${(sx(p20.outlet_pct) + 10).toFixed(1)}" y="${(sy(k.top20_share_pct) - 6).toFixed(1)}" font-size="11" font-weight="700" class="svg-axis-ink">Top 20% = ${k.top20_share_pct}%</text>
        <text x="${pL + pw / 2}" y="${H - 8}" text-anchor="middle" font-size="11" class="svg-axis-muted">% of billed shops (ranked high → low)</text></svg></div>
        <div id="tip-pareto" class="svg-tooltip" role="status">Top ${k.top20_n} shops (20%) generate ${k.top20_share_pct}% of billing.</div>`;
    }

    elContent.innerHTML = `${headline}${kpiHtml}
      <section class="card" aria-labelledby="h-stack">
        <div class="inline-wrap"><h2 id="h-stack" class="panel-title" style="margin:0;">Revenue by month (stacked by type)</h2>${renderTableToggleBtn("stack")}</div>
        <p class="sowhat"><strong>So what:</strong> Fewer shops billed in recent months, so keeping core accounts active protects total volume.</p>
        ${stackBody}
        <p class="caveat">Source: positive-unit rows in <code>billing_clean.csv</code>. Billing only — no receivables ledger.</p>
      </section>
      <section class="card" aria-labelledby="h-pareto">
        <div class="inline-wrap"><h2 id="h-pareto" class="panel-title" style="margin:0;">Revenue concentration</h2>${renderTableToggleBtn("pareto")}</div>
        <p class="sowhat"><strong>So what:</strong> Losing even a few top-tier shops hurts more than losing dozens of occasional buyers.</p>
        ${paretoBody}
        <p class="caveat">Source: filtered positive-unit rows in <code>billing_clean.csv</code>.</p>
      </section>`;

    if (window.CC_UI) {
      window.CC_UI.animateCounter(document.getElementById("kpi-act"), k.active_latest_month, (v) => String(Math.round(v)));
      window.CC_UI.animateCounter(document.getElementById("kpi-units"), k.units_total, (v) => Math.round(v).toLocaleString("en-IN"));
    }
  }

  function renderOutlets(d) {
    const cNb = d.correlations.all_nonburst;
    const cRaw = d.correlations.all_raw;
    const med = d.quadrant_medians;
    const ret = d.retention;
    const lastRet = ret.series[ret.series.length - 1] || { month: "", retained_count: 0, retained_pct: 0 };

    const headline = `<p class="kp-hero-sentence">Visits barely follow value in the old log (not verified) — highlighted dots are larger shops visited less than median.</p>`;

    const showScatterTable = !!state.tableToggles.scatter;
    let scatterBody = "";
    if (showScatterTable) {
      scatterBody = `<div class="table-scroll" tabindex="0" role="region" aria-label="Outlets visits vs revenue table">
        <table class="data-table"><thead><tr><th>Outlet</th><th>Town</th><th>Type</th><th>Visits (90d, old log)</th><th>Revenue</th><th>Score</th></tr></thead>
        <tbody>${d.scatter.slice(0, 120).map((p) => `<tr><td><a href="/?outlet=${encodeURIComponent(p.outlet_code)}">${esc(p.outlet_code)}</a> ${esc(p.outlet_name)}</td><td>${esc(p.town)}</td><td>${esc(p.type)}</td><td class="tabular">${p.visits_nonburst_90d}</td><td class="tabular">${inrShort(p.total_value_6m)}</td><td class="tabular">${p.priority_score.toFixed(1)}</td></tr>`).join("")}</tbody></table></div>`;
    } else {
      const W = 680, H = 290, pL = 56, pR = 20, pT = 20, pB = 40;
      const pw = W - pL - pR, ph = H - pT - pB;
      const maxX = Math.max(1, ...d.scatter.map((p) => p.visits_nonburst_90d));
      const maxY = Math.max(1, ...d.scatter.map((p) => p.total_value_6m));
      const sx = (x) => pL + (x / maxX) * pw;
      const sy = (y) => pT + ph - (y / maxY) * ph;
      const qx = sx(Math.min(maxX, med.visits_nonburst_median));
      const qy = sy(Math.min(maxY, med.value_median_rs));
      const dots = d.scatter
        .map((p) => {
          const isHot = p.total_value_6m >= med.value_median_rs && p.visits_nonburst_90d <= med.visits_nonburst_median && p.total_value_6m > 0;
          const col = isHot ? "var(--kp-accent)" : p.total_value_6m === 0 ? "var(--hairline)" : "var(--muted)";
          const op = isHot ? "0.88" : "0.52";
          return `<a href="/?outlet=${encodeURIComponent(p.outlet_code)}" aria-label="${esc(p.outlet_code)} ${esc(p.outlet_name)}: ${p.visits_nonburst_90d} visits, ${inrCr(p.total_value_6m)}">
            <circle cx="${sx(p.visits_nonburst_90d).toFixed(1)}" cy="${sy(p.total_value_6m).toFixed(1)}" r="${isHot ? "4.1" : "3.2"}" fill="${col}" fill-opacity="${op}" tabindex="0" data-tip-target="tip-scatter" data-tip="${esc(p.outlet_code)} ${esc(p.outlet_name)} (${esc(p.town)}): ${p.visits_nonburst_90d} visits (old log), ${inrCr(p.total_value_6m)} — click to open"/>
          </a>`;
        })
        .join("");
      const ticks = [0, 0.5, 1].map((t) => `<line x1="${pL}" y1="${sy(maxY * t).toFixed(1)}" x2="${W - pR}" y2="${sy(maxY * t).toFixed(1)}" class="svg-grid-line" stroke-width="1"/><text x="${pL - 6}" y="${(sy(maxY * t) + 4).toFixed(1)}" text-anchor="end" font-size="11" class="svg-axis-muted">${(maxY * t / 1e7).toFixed(1)}Cr</text>`).join("");
      scatterBody = `<div class="chart-wrap"><svg viewBox="0 0 ${W} ${H}" class="svg-chart" role="img" aria-label="Visits versus revenue quadrant scatter chart">${ticks}
        <line x1="${qx.toFixed(1)}" y1="${pT}" x2="${qx.toFixed(1)}" y2="${pT + ph}" stroke="var(--kp-ochre)" stroke-dasharray="4 4" stroke-width="1.3"/>
        <line x1="${pL}" y1="${qy.toFixed(1)}" x2="${W - pR}" y2="${qy.toFixed(1)}" stroke="var(--kp-ochre)" stroke-dasharray="4 4" stroke-width="1.3"/>
        <text x="${pL + 8}" y="${pT + 14}" font-size="10" font-weight="700" fill="var(--kp-accent-text)">High value · fewer visits</text>
        ${dots}
        <text x="${pL + pw / 2}" y="${H - 8}" text-anchor="middle" font-size="11" class="svg-axis-muted">Visits in 90d, excl. 260 burst rows (old log (not verified))</text></svg></div>
        <div id="tip-scatter" class="svg-tooltip" role="status" title="All outlets incl. bursts: Pearson ${cRaw.pearson_r.toFixed(4)}, Spearman ${cRaw.spearman_rho.toFixed(4)}">Click any dot to open that shop's brief. Hover for details (excl. 260 burst visits: link strength ${cNb.pearson_r.toFixed(2)}).</div>`;
    }

    const showRetTable = !!state.tableToggles.retention;
    let retBody = "";
    if (showRetTable) {
      retBody = `<div class="table-scroll" tabindex="0" role="region" aria-label="Cohort retention table">
        <table class="data-table"><thead><tr><th>Month</th><th>Retained shops</th><th>% of ${esc(ret.cohort_month)} cohort (${ret.cohort_size})</th></tr></thead>
        <tbody>${ret.series.map((s) => `<tr><td>${esc(s.month)}</td><td class="tabular">${s.retained_count}</td><td class="tabular">${s.retained_pct}%</td></tr>`).join("")}</tbody></table></div>`;
    } else {
      const W = 680, H = 220, pL = 50, pR = 26, pT = 22, pB = 34;
      const pw = W - pL - pR, ph = H - pT - pB;
      const step = ret.series.length > 1 ? pw / (ret.series.length - 1) : 0;
      const pts = ret.series.map((s, i) => `${(pL + step * i).toFixed(1)},${(pT + ph - (s.retained_pct / 100) * ph).toFixed(1)}`).join(" ");
      const dots = ret.series.map((s, i) => {
        const cx = pL + step * i;
        const cy = pT + ph - (s.retained_pct / 100) * ph;
        const isEnd = i === 0 || i === ret.series.length - 1;
        return `<circle cx="${cx.toFixed(1)}" cy="${cy.toFixed(1)}" r="${isEnd ? "5" : "4"}" fill="${isEnd ? "var(--kp-accent)" : "var(--kp-muted)"}" tabindex="0" data-tip-target="tip-ret" data-tip="${esc(s.month)}: ${s.retained_count}/${ret.cohort_size} (${s.retained_pct}%) still billing"/>
                ${isEnd ? `<text x="${cx.toFixed(1)}" y="${(cy - 10).toFixed(1)}" text-anchor="middle" font-size="10" font-weight="700" class="svg-axis-ink">${s.retained_pct}%</text>` : ""}
                <text x="${cx.toFixed(1)}" y="${H - 12}" text-anchor="middle" font-size="11" class="svg-axis-muted">${esc(s.month)}</text>`;
      }).join("");
      const ticks = [0, 50, 100].map((v) => `<line x1="${pL}" y1="${(pT + ph - (v / 100) * ph).toFixed(1)}" x2="${W - pR}" y2="${(pT + ph - (v / 100) * ph).toFixed(1)}" class="svg-grid-line" stroke-width="1"/><text x="${pL - 6}" y="${(pT + ph - (v / 100) * ph + 4).toFixed(1)}" text-anchor="end" font-size="11" class="svg-axis-muted">${v}%</text>`).join("");
      retBody = `<div class="chart-wrap"><svg viewBox="0 0 ${W} ${H}" class="svg-chart" role="img" aria-label="Retention curve of first-month billing cohort">${ticks}<polyline fill="none" stroke="var(--kp-muted)" stroke-width="2.5" points="${pts}"/>${dots}</svg></div>
        <div id="tip-ret" class="svg-tooltip" role="status">${ret.cohort_size} shops billed in ${esc(ret.cohort_month)}; ${lastRet.retained_count} (${lastRet.retained_pct}%) still billed in ${esc(lastRet.month)}.</div>`;
    }

    elContent.innerHTML = `${headline}
      <section class="card">
        <div class="inline-wrap"><h2 class="panel-title" style="margin:0;">Visits vs value <span class="kp-badge kp-badge-ochre">old log (not verified)</span></h2>${renderTableToggleBtn("scatter")}</div>
        <p class="sowhat"><strong>So what:</strong> Steer coaching time to sand-highlighted shops — big accounts receiving fewer visits.</p>
        ${scatterBody}
        <p class="caveat">Source: <code>outlet_features.csv</code> + <code>billing_clean.csv</code>. Crosshair = billed medians (${med.visits_nonburst_median} visits, ${inrShort(med.value_median_rs)}).</p>
      </section>
      <section class="card">
        <div class="inline-wrap"><h2 class="panel-title" style="margin:0;">${esc(ret.cohort_month)} billing cohort retention</h2>${renderTableToggleBtn("retention")}</div>
        <p class="sowhat"><strong>So what:</strong> Once a shop skips a month, bringing them back takes a direct counter visit.</p>
        ${retBody}
        <p class="caveat">Source: positive-unit rows in <code>billing_clean.csv</code>.</p>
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
    const sortHdr = (k, lbl, tip) => `<th aria-sort="${state.sortKey === k ? (state.sortDir === "asc" ? "ascending" : "descending") : "none"}"><button type="button" class="sort-btn" data-sort="${k}" title="${esc(tip || lbl)}"><span class="${tip ? "kp-th-hint" : ""}">${lbl}</span>${state.sortKey === k ? (state.sortDir === "asc" ? " ↑" : " ↓") : ""}</button></th>`;

    const headline = `<p class="kp-hero-sentence">These patterns help plan supportive ride-alongs and coaching conversations — <strong>never</strong> for blaming reps.</p>`;

    const hm = d.heatmap;
    const showHmTable = !!state.tableToggles.heatmap;
    let hmBody = "";
    if (showHmTable) {
      hmBody = `<div class="table-scroll" tabindex="0" role="region" aria-label="Weekday by hour visit counts table">
        <table class="data-table"><thead><tr><th>Day</th>${hm.hours.map((h) => `<th>${h}h</th>`).join("")}</tr></thead>
        <tbody>${hm.weekdays.map((wd, wi) => `<tr><th>${wd}</th>${hm.grid[wi].map((v) => `<td class="tabular">${v}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
    } else {
      const cw = 22, ch = 22, pL = 40, pT = 18;
      const W = pL + 24 * cw + 8, H = pT + 7 * ch + 22;
      const maxC = Math.max(1, hm.max_cell);
      const cells = hm.weekdays
        .map((wd, wi) => {
          const rowCells = hm.grid[wi]
            .map((v, hi) => {
              const op = v === 0 ? 1 : 0.25 + 0.75 * (v / maxC);
              const fill = v === 0 ? "var(--surface-alt)" : "var(--kp-accent)";
              return `<rect x="${pL + hi * cw}" y="${pT + wi * ch}" width="${cw - 2}" height="${ch - 2}" rx="3" fill="${fill}" fill-opacity="${op.toFixed(2)}" tabindex="0" data-tip-target="tip-hm" data-tip="${wd} ${String(hi).padStart(2, "0")}:00 — ${v} logged visit(s) (old log (not verified))"/>`;
            })
            .join("");
          return `<text x="${pL - 6}" y="${pT + wi * ch + 14}" text-anchor="end" font-size="11" class="svg-axis-muted">${wd}</text>${rowCells}`;
        })
        .join("");
      const xLbls = [0, 6, 9, 12, 15, 18, 21, 23].map((h) => `<text x="${pL + h * cw + cw / 2 - 1}" y="${H - 6}" text-anchor="middle" font-size="10" class="svg-axis-muted">${h}h</text>`).join("");
      hmBody = `<div class="chart-wrap"><svg viewBox="0 0 ${W} ${H}" class="svg-chart" role="img" aria-label="Weekday by hour heatmap of old visit log">${cells}${xLbls}</svg></div>
        <div id="tip-hm" class="svg-tooltip" role="status">${hm.total_rows} historical rows plotted (old log (not verified)). Hover or focus a square for count.</div>`;
    }

    elContent.innerHTML = `${headline}
      <section class="card">
        <h2 class="panel-title">Coaching scorecard <span class="kp-badge kp-badge-ochre">old log (not verified)</span></h2>
        <p class="sowhat"><strong>So what:</strong> Hover any column heading for a plain-language explanation; shaded cells mark coaching check-in points.</p>
        <div class="table-scroll" tabindex="0" role="region" aria-label="Sortable BDM coaching scorecard table">
          <table class="data-table">
            <thead><tr>
              ${sortHdr("bdm_name", "BDM", "Field representative and territory")}
              ${sortHdr("revenue_rs_in_view", "Revenue", "Positive-unit billing inside active filters")}
              ${sortHdr("active_outlets_in_view", "Active shops", "Shops with positive billing / total shops")}
              ${sortHdr("top20_visited_ge4_pct", "Top-shop visits", "% of top-20% shops visited 4+ times in 90d (old log)")}
              ${sortHdr("exact_00_checkin_pct", "Exact-hour times", "% logged at :00 minutes exactly — random is ~1.7% (old log)")}
              ${sortHdr("blank_duration_pct", "Missing duration", "% of old-log rows with no duration saved")}
              ${sortHdr("closed_ge20m_pct", "Long closed visits", "% of closed/unavailable visits claiming 20+ min (old log)")}
            </tr></thead>
            <tbody>${rows
              .map(
                (r) => `<tr>
                  <td><strong>${esc(r.bdm_name)}</strong><br><span class="muted">${esc(r.bdm_code)} · ${esc(r.territory)}</span></td>
                  <td class="tabular">${inrCr(r.revenue_rs_in_view)}<span class="inline-bar-track"><span class="inline-bar-fill" style="width:${Math.round((r.revenue_rs_in_view / maxRev) * 100)}%;background:var(--kp-accent);"></span></span></td>
                  <td class="tabular">${r.active_outlets_in_view}/${r.outlets_in_view}</td>
                  <td class="tabular ${r.top20_visited_ge4_pct >= 85 ? "kp-shade-olive" : ""}">${r.top20_visited_ge4_pct.toFixed(1)}%</td>
                  <td class="tabular ${r.exact_00_checkin_pct >= 8 ? "kp-shade-ochre" : ""}">${r.exact_00_checkin_pct.toFixed(1)}%</td>
                  <td class="tabular">${r.blank_duration_pct.toFixed(1)}%</td>
                  <td class="tabular ${r.closed_ge20m_pct >= 45 ? "kp-shade-ochre" : ""}">${r.closed_ge20m_pct.toFixed(1)}%</td>
                </tr>`
              )
              .join("")}</tbody>
          </table>
        </div>
        <p class="caveat">Source: <code>billing_clean.csv</code> + <code>bdm_quality.csv</code> (old log (not verified), May–Jul 2026). Flags are for coaching, not accusation.</p>
      </section>
      <section class="card">
        <div class="inline-wrap"><h2 class="panel-title" style="margin:0;">When old visits were logged <span class="kp-badge kp-badge-ochre">old log (not verified)</span></h2>${renderTableToggleBtn("heatmap")}</div>
        <p class="sowhat"><strong>So what:</strong> Filter by BDM above to spot Sunday or late-night batch entries for coaching discussion.</p>
        ${hmBody}
        <p class="caveat">Source: <code>visits_clean.csv</code> (old log (not verified)).</p>
      </section>`;
  }

  function renderHBar(items, color) {
    const maxV = Math.max(1, ...items.map((x) => x.count));
    return items
      .map(
        (it) => `<div class="hbar-row">
          <div class="hbar-label"><span>${esc(it.status)}</span><strong class="tabular">${it.count}</strong></div>
          <div class="hbar-track"><div class="hbar-fill" style="width:${Math.round((it.count / maxV) * 100)}%;background:${color};"></div></div>
        </div>`
      )
      .join("");
  }

  function renderQuality(d) {
    const dr = d.duration_reliability;
    const dup = d.open_duplicates;
    const app = d.app_visits_summary;
    const headline = `<p class="kp-hero-sentence">In the old log, closed/unavailable visits claimed 20+ min <strong>${dr.closed_ge20m_pct}%</strong> of the time — virtually identical to open visits (<strong>${dr.other_ge20m_pct}%</strong>).</p>`;

    elContent.innerHTML = `${headline}
      <section class="kpi-grid-4" aria-label="Data trust metrics">
        <div class="card" style="margin:0;">
          <span class="kpi-label">Long closed visits (old log)</span>
          <div class="kpi-val tabular">${dr.closed_ge20m_pct}%</div>
          <div class="muted tabular">${dr.closed_ge20m} / ${dr.closed_total} rows</div>
        </div>
        <div class="card" style="margin:0;">
          <span class="kpi-label">Long other visits (old log)</span>
          <div class="kpi-val tabular">${dr.other_ge20m_pct}%</div>
          <div class="muted tabular">${dr.other_ge20m} / ${dr.other_total} rows</div>
        </div>
        <div class="card" style="margin:0;">
          <span class="kpi-label">Open duplicate pairs</span>
          <div class="kpi-val tabular">${dup.pair_count}</div>
          <div class="muted">${dup.outlet_count} records kept separate</div>
        </div>
        <div class="card" style="margin:0;">
          <span class="kpi-label">New app visits (live)</span>
          <div class="kpi-val tabular">${app.total_visits}</div>
          <div class="muted">Sample replays excluded</div>
        </div>
      </section>
      <section class="card">
        <h2 class="panel-title">New app check-ins &amp; promise follow-through <span class="kp-badge kp-badge-olive">App-saved only</span></h2>
        <p class="sowhat"><strong>So what:</strong> App-computed timers and honest location labels replace guesswork with trustworthy coaching facts.</p>
        ${
          app.total_visits === 0
            ? `<div class="banner banner-slate" style="margin:0;">No app-saved visits match the active filters yet. Save visits in Beat to populate this panel (sample replays are excluded).</div>`
            : `<div class="analytics-two">
                 <div><p class="section-label">Check-in status mix</p>${renderHBar(app.checkin_counts, "var(--kp-olive)")}</div>
                 <div><p class="section-label">Promise follow-through (${app.promise_not_recorded} without prior chip)</p>${renderHBar(app.promise_counts, "var(--kp-accent)")}</div>
               </div>`
        }
        <p class="caveat">Source: SQLite <code>new_visits</code> only — separate from the old log (not verified).</p>
      </section>
      <section class="card">
        <h2 class="panel-title">Open duplicate / nearby pairs (${dup.pair_count} pairs)</h2>
        <p class="sowhat"><strong>So what:</strong> Records stay flagged, never merged, until Finance confirms split billing codes.</p>
        <div class="table-scroll" tabindex="0" role="region" aria-label="Open duplicate pairs table">
          <table class="data-table"><thead><tr><th>Pair</th><th>Town</th><th>Distance</th><th>Rule</th></tr></thead>
          <tbody>${dup.pairs.map((p) => `<tr><td><strong>${esc(p.pair)}</strong></td><td>${esc(p.town)}</td><td class="tabular">${esc(p.distance_m)}</td><td>${esc(p.pair_type)}</td></tr>`).join("")}</tbody></table>
        </div>
        <p class="caveat">Source: <code>shared_wall_pairs.csv</code> plus no-coordinate name+phone pair <code>OA0329 / OA0801</code>.</p>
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
    af.towns.forEach((t) => { const o = document.createElement("option"); o.value = t; o.textContent = t; elTown.appendChild(o); });
    af.types.forEach((t) => { const o = document.createElement("option"); o.value = t; o.textContent = t; elType.appendChild(o); });
    af.bdms.forEach((b) => { const o = document.createElement("option"); o.value = b.bdm_code; o.textContent = `${b.bdm_name} (${b.bdm_code})`; elBdm.appendChild(o); });
    af.months.forEach((m) => {
      const o1 = document.createElement("option"); o1.value = m; o1.textContent = m; elFrom.appendChild(o1);
      const o2 = document.createElement("option"); o2.value = m; o2.textContent = m; elTo.appendChild(o2);
    });
    state.town = decodeToken(hashMap.town, af.towns);
    state.type = decodeToken(hashMap.type, af.types);
    state.bdm = decodeToken(hashMap.bdm, af.bdms.map((b) => b.bdm_code));
    state.from_month = decodeToken(hashMap.from, af.months) || af.months[0] || "";
    state.to_month = decodeToken(hashMap.to, af.months) || af.months[af.months.length - 1] || "";
    elTown.value = state.town; elType.value = state.type; elBdm.value = state.bdm; elFrom.value = state.from_month; elTo.value = state.to_month;
  }

  async function loadTab() {
    updateCsvAndTabs();
    writeHash();
    elContent.innerHTML = `<div class="card skeleton-card"><div class="skel skel-lg"></div><div class="skel"></div><div class="skel skel-sm"></div></div>`;
    const q = queryString();
    try {
      const res = await fetch(`/api/analytics/${state.tab}${q ? "?" + q : ""}`);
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
  [[elTown, "town"], [elType, "type"], [elBdm, "bdm"], [elFrom, "from_month"], [elTo, "to_month"]].forEach(([el, key]) => {
    el.addEventListener("change", () => {
      state[key] = el.value;
      if (state.from_month && state.to_month && state.from_month > state.to_month) {
        if (key === "from_month") { state.to_month = state.from_month; elTo.value = state.to_month; }
        else { state.from_month = state.to_month; elFrom.value = state.from_month; }
      }
      loadTab();
    });
  });

  initFilters(readHash()).then(loadTab).catch(() => {
    elContent.innerHTML = `<div class="card"><p class="banner banner-red" style="margin:0;">Could not load analytics filters.</p></div>`;
  });
})();
