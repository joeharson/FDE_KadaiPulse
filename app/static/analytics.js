/* Read-only Analytics page — inline SVG only, zero external chart libraries. */
(function () {
  "use strict";

  const elAsof = document.getElementById("analytics-asof");
  const elContent = document.getElementById("analytics-content");

  function esc(s) {
    return String(s ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function inrCr(v) {
    return `Rs ${(Number(v || 0) / 1e7).toFixed(2)} Cr`;
  }

  function renderScatterSvg(points) {
    const W = 680;
    const H = 290;
    const padL = 62;
    const padR = 18;
    const padT = 18;
    const padB = 42;
    const plotW = W - padL - padR;
    const plotH = H - padT - padB;

    const maxX = Math.max(1, ...points.map((p) => p.visits_nonburst_90d));
    const maxY = Math.max(1, ...points.map((p) => p.total_value_6m));

    const sx = (x) => padL + (x / maxX) * plotW;
    const sy = (y) => padT + plotH - (y / maxY) * plotH;

    const yTicks = [0, 0.25, 0.5, 0.75, 1].map((t) => {
      const val = maxY * t;
      const y = sy(val);
      return `<line x1="${padL}" y1="${y.toFixed(1)}" x2="${W - padR}" y2="${y.toFixed(1)}" stroke="#e2e8f0" stroke-width="1"/>
              <text x="${padL - 8}" y="${(y + 4).toFixed(1)}" text-anchor="end" font-size="11" fill="#334155">${(val / 1e7).toFixed(1)}Cr</text>`;
    }).join("");

    const xStep = Math.max(1, Math.ceil(maxX / 5));
    const xTicks = [];
    for (let x = 0; x <= maxX; x += xStep) {
      const px = sx(x);
      xTicks.push(
        `<line x1="${px.toFixed(1)}" y1="${padT}" x2="${px.toFixed(1)}" y2="${padT + plotH}" stroke="#f1f5f9" stroke-width="1"/>
         <text x="${px.toFixed(1)}" y="${H - 22}" text-anchor="middle" font-size="11" fill="#334155">${x}</text>`
      );
    }

    const dots = points
      .map((p) => {
        const cx = sx(p.visits_nonburst_90d).toFixed(1);
        const cy = sy(p.total_value_6m).toFixed(1);
        const col = p.total_value_6m === 0 ? "#64748b" : p.visits_nonburst_90d <= 2 && p.total_value_6m >= 1e7 ? "#991b1b" : "#1d4ed8";
        return `<circle cx="${cx}" cy="${cy}" r="3.4" fill="${col}" fill-opacity="0.7">
                  <title>${esc(p.outlet_code)} ${esc(p.outlet_name)} (${esc(p.town)}): ${p.visits_nonburst_90d} non-burst visits, ${inrCr(p.total_value_6m)}</title>
                </circle>`;
      })
      .join("");

    return `<svg viewBox="0 0 ${W} ${H}" class="svg-chart" role="img" aria-label="Scatter chart of non-burst visits versus 6-month revenue across 820 outlets">
      ${yTicks}
      ${xTicks.join("")}
      <line x1="${padL}" y1="${padT}" x2="${padL}" y2="${padT + plotH}" stroke="#475569" stroke-width="1.5"/>
      <line x1="${padL}" y1="${padT + plotH}" x2="${W - padR}" y2="${padT + plotH}" stroke="#475569" stroke-width="1.5"/>
      ${dots}
      <text x="${padL + plotW / 2}" y="${H - 4}" text-anchor="middle" font-size="12" font-weight="700" fill="#0f172a">Non-burst visits (90 days, old log (not verified))</text>
      <text x="15" y="${padT + plotH / 2}" text-anchor="middle" font-size="12" font-weight="700" fill="#0f172a" transform="rotate(-90 15 ${padT + plotH / 2})">6-mo billing (Rs Cr)</text>
    </svg>`;
  }

  function renderHBarRows(items, color) {
    const maxV = Math.max(1, ...items.map((x) => x.count));
    return items
      .map((it) => {
        const pct = Math.round((it.count / maxV) * 100);
        return `<div class="hbar-row">
          <div class="hbar-label"><span>${esc(it.status)}</span><strong>${it.count}</strong></div>
          <div class="hbar-track" role="img" aria-label="${esc(it.status)}: ${it.count}">
            <div class="hbar-fill" style="width:${pct}%;background:${color};"></div>
          </div>
        </div>`;
      })
      .join("");
  }

  function render(data) {
    elAsof.textContent = `As of ${data.as_of_date}`;
    const cAllNb = data.correlations.all_nonburst;
    const cAllRaw = data.correlations.all_raw;
    const cBillNb = data.correlations.billed_nonburst;
    const app = data.app_visits_summary;

    const qualityRows = data.bdm_quality
      .map(
        (b) => `<tr>
          <td><strong>${esc(b.bdm_name)}</strong><br><span class="muted">${esc(b.bdm_code)} · ${esc(b.territory)}</span></td>
          <td>${b.visits_raw}</td>
          <td>${b.burst_visits_off_terr}</td>
          <td>${b.visits_nonburst}</td>
          <td>${b.visits_per_day_raw.toFixed(2)}</td>
          <td>${b.top20_visited_ge4_pct.toFixed(1)}%</td>
          <td>${b.exact_00_checkin_pct.toFixed(1)}%</td>
          <td>${b.blank_duration_pct.toFixed(1)}%</td>
          <td>${b.closed_ge20m_pct.toFixed(1)}%</td>
          <td>${b.dup_same_day_rows}</td>
        </tr>`
      )
      .join("");

    const appSectionBody =
      app.total_visits === 0
        ? `<div class="banner banner-slate" style="margin:0;">No app-saved visits yet. Save visits in the BDM App to populate promise follow-through and check-in status mix.</div>`
        : `<div class="analytics-two">
             <div>
               <p class="section-label">Promise follow-through chips (${app.total_visits} visits; ${app.promise_not_recorded} without prior chip)</p>
               ${renderHBarRows(app.promise_counts, "#1d4ed8")}
             </div>
             <div>
               <p class="section-label">Check-in status mix (app-saved visits)</p>
               ${renderHBarRows(app.checkin_counts, "#166534")}
             </div>
           </div>`;

    elContent.innerHTML = `
      <section class="card" aria-labelledby="panel-scatter-h">
        <h2 id="panel-scatter-h" class="panel-title">Visits vs 6-Month Revenue <span class="pill pill-amber">old log (not verified)</span></h2>
        <p class="sowhat"><strong>So what:</strong> Visit effort does not track revenue — high-value shops are frequently under-visited while Rs 0 shops absorb repeated visits.</p>
        <div class="corr-strip">
          <span class="pill pill-slate">All ${cAllNb.n} (excl. 260 bursts): r = ${cAllNb.pearson_r.toFixed(4)}, rho = ${cAllNb.spearman_rho.toFixed(4)}</span>
          <span class="pill pill-slate">All ${cAllRaw.n} (raw): r = ${cAllRaw.pearson_r.toFixed(4)}, rho = ${cAllRaw.spearman_rho.toFixed(4)}</span>
          <span class="pill pill-slate">Billed ${cBillNb.n} (excl. bursts): r = ${cBillNb.pearson_r.toFixed(4)}, rho = ${cBillNb.spearman_rho.toFixed(4)}</span>
        </div>
        <div class="chart-wrap">${renderScatterSvg(data.scatter)}</div>
        <p class="legend-note">
          <span class="dot" style="background:#991b1b;"></span> Rs 1 Cr+ &amp; &le;2 visits &nbsp;
          <span class="dot" style="background:#1d4ed8;"></span> Billed outlet &nbsp;
          <span class="dot" style="background:#64748b;"></span> Rs 0 outlet
        </p>
        <p class="caveat"><strong>Data source &amp; caveat:</strong> ${esc(data.sources.scatter)}. Historical visit logs are untrusted; correlations are computed directly from existing cleaned outputs with 260 off-territory burst visits excluded.</p>
      </section>

      <section class="card" aria-labelledby="panel-qual-h">
        <h2 id="panel-qual-h" class="panel-title">BDM Visit-Log Quality Table <span class="pill pill-amber">old log (not verified)</span></h2>
        <p class="sowhat"><strong>So what:</strong> Closed/unavailable visits look just as long (&ge;20 min) as completed visits, proving legacy durations cannot be trusted anywhere.</p>
        <div class="table-scroll" tabindex="0" role="region" aria-label="Scrollable BDM visit-log quality table">
          <table class="data-table">
            <thead>
              <tr>
                <th>BDM</th>
                <th>Raw visits</th>
                <th>Burst off-terr</th>
                <th>Non-burst</th>
                <th>Visits/day</th>
                <th>Top-20 &ge;4 visits</th>
                <th>:00 check-in</th>
                <th>Blank dur</th>
                <th>Closed &ge;20m</th>
                <th>Same-day dup</th>
              </tr>
            </thead>
            <tbody>${qualityRows}</tbody>
          </table>
        </div>
        <p class="caveat"><strong>Data source &amp; caveat:</strong> ${esc(data.sources.bdm_quality)}. Values describe historical May–Jul 2026 logs only — use for pilot context, not performance scoring.</p>
      </section>

      <section class="card" aria-labelledby="panel-app-h">
        <h2 id="panel-app-h" class="panel-title">App Follow-Through &amp; Check-In Mix <span class="pill pill-green">App-saved visits</span></h2>
        <p class="sowhat"><strong>So what:</strong> Tracks honest field verification (verified vs ambiguous vs unverifiable) and whether last visit's promises actually closed.</p>
        ${appSectionBody}
        <p class="caveat"><strong>Data source &amp; caveat:</strong> ${esc(data.sources.app_visits)}. Live counts from SQLite; separate from the historical old log (not verified).</p>
      </section>
    `;
  }

  async function load() {
    try {
      const res = await fetch("/api/analytics");
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      render(await res.json());
    } catch {
      elContent.innerHTML = `<div class="card"><p class="banner banner-red" style="margin:0;">Could not load analytics data.</p></div>`;
    }
  }

  load();
})();
