/* Read-only Live Board — SSE with automatic 5-second polling fallback. */
(function () {
  "use strict";

  const POLL_MS = 5000;
  let bdmFilter = "";
  let statusFilter = "";
  let pollTimer = null;
  let es = null;
  let bdmListPopulated = false;
  let currentDate = deviceDateISO();

  const elBadge = document.getElementById("stream-badge");
  const elDateBadge = document.getElementById("live-date-badge");
  const elCounts = document.getElementById("live-counts");
  const elNote = document.getElementById("live-tally-note");
  const elBdmSelect = document.getElementById("filter-bdm");
  const elFeed = document.getElementById("live-feed");

  function deviceDateISO() {
    const d = new Date();
    return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  }

  function esc(s) {
    return String(s ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function inrShort(v) {
    const n = Number(v || 0);
    if (n === 0) return "Rs 0";
    if (n >= 1e7) return `Rs ${(n / 1e7).toFixed(2)} Cr`;
    if (n >= 1e5) return `Rs ${(n / 1e5).toFixed(1)}L`;
    return `Rs ${Math.round(n).toLocaleString("en-IN")}`;
  }

  function fmtTime(iso) {
    try {
      const d = new Date(iso);
      return d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
    } catch {
      return String(iso || "");
    }
  }

  function fmtDur(sec) {
    const s = Math.max(0, Math.round(Number(sec || 0)));
    if (s < 60) return `${s}s`;
    return `${Math.floor(s / 60)}m ${s % 60}s`;
  }

  function setStreamState(connected, label) {
    elBadge.className = connected ? "pill pill-green" : "pill pill-amber";
    elBadge.textContent = label;
    if (connected) {
      if (pollTimer) {
        clearInterval(pollTimer);
        pollTimer = null;
      }
    } else if (!pollTimer) {
      pollTimer = setInterval(fetchBoard, POLL_MS);
    }
  }

  function renderCounts(c, dateStr) {
    elDateBadge.textContent = dateStr;
    elNote.textContent = `Counts visits saved today (${dateStr}, this device's date).`;
    elCounts.innerHTML = `
      <div class="tally-cell"><span class="tally-val">${c.total}</span><span class="tally-lbl">Total</span></div>
      <div class="tally-cell"><span class="tally-val">${c.verified}</span><span class="tally-lbl">Verified</span></div>
      <div class="tally-cell"><span class="tally-val">${c.location_ambiguous}</span><span class="tally-lbl">Ambiguous</span></div>
      <div class="tally-cell"><span class="tally-val">${c.unverifiable}</span><span class="tally-lbl">Unverifiable</span></div>
      <div class="tally-cell"><span class="tally-val">${c.completed}</span><span class="tally-lbl">Done</span></div>
      <div class="tally-cell"><span class="tally-val">${c.attempts}</span><span class="tally-lbl">Attempts</span></div>
      <div class="tally-cell"><span class="tally-val">${inrShort(c.collected_rs)}</span><span class="tally-lbl">Collected</span></div>
      <div class="tally-cell"><span class="tally-val">${c.next_order_units}</span><span class="tally-lbl">Order units</span></div>
    `;
  }

  function statusPill(st) {
    if (st === "verified") return `<span class="pill pill-green">verified</span>`;
    if (st === "location_ambiguous") return `<span class="pill pill-amber">location_ambiguous</span>`;
    return `<span class="pill pill-red">${esc(st || "unverifiable")}</span>`;
  }

  function renderFeed(visits) {
    if (!visits.length) {
      elFeed.innerHTML = `<div class="card empty-detail" role="status">
        <p style="margin:0;font-weight:700;color:var(--ink);">No visits saved yet today</p>
        <p class="muted" style="margin:6px 0 0;">As BDMs tap Save Visit in the app, rows appear here immediately.</p>
      </div>`;
      return;
    }

    elFeed.innerHTML = `<div class="live-list">
      ${visits
        .map((v) => {
          const outcomeChip =
            v.outcome_status === "completed"
              ? `<span class="pill pill-blue">Done</span>`
              : `<span class="pill pill-amber">Revisit (${esc(v.outcome_status.replace("_", " "))})</span>`;
          const promiseChip = v.promise_status
            ? `<span class="pill pill-slate">Promise: ${esc(v.promise_status)}</span>`
            : "";
          const srcChip = v.confirmation_source
            ? `<span class="pill pill-amber">${esc(v.confirmation_source)}</span>`
            : "";
          const offlineChip = v.saved_offline
            ? `<span class="pill pill-slate">Synced from offline</span>`
            : "";
          return `<article class="card live-row">
            <div class="inline-row" style="flex-wrap:wrap;gap:6px;">
              <div>
                <strong class="live-outlet">${esc(v.outlet_name)}</strong>
                <span class="muted">(${esc(v.outlet_code)})</span>
              </div>
              <span class="pill pill-slate">${esc(fmtTime(v.saved_at))} · ${fmtDur(v.duration_seconds)}</span>
            </div>
            <p class="muted" style="margin:4px 0 6px;">${esc(v.bdm_name)} (${esc(v.bdm_code)} · ${esc(v.territory)}) · ${esc(v.outlet_type)}</p>
            <div class="tag-row" style="margin-top:0;">
              ${statusPill(v.checkin_status)}
              ${outcomeChip}
              ${srcChip}
              ${promiseChip}
              ${offlineChip}
            </div>
            <p class="muted" style="margin:6px 0 0;">Collected: <strong>${inrShort(v.collected_amount_rs)}</strong> · Next order: <strong>${Number(v.next_order_units || 0)} units</strong></p>
          </article>`;
        })
        .join("")}
    </div>`;
  }

  async function fetchBoard() {
    currentDate = deviceDateISO();
    const qs = new URLSearchParams({ date: currentDate });
    if (bdmFilter) qs.set("bdm", bdmFilter);
    if (statusFilter) qs.set("status", statusFilter);
    try {
      const res = await fetch(`/api/live-board?${qs.toString()}`);
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();
      if (!bdmListPopulated && Array.isArray(data.bdms)) {
        data.bdms.forEach((b) => {
          const opt = document.createElement("option");
          opt.value = b.bdm_code;
          opt.textContent = `${b.bdm_name} (${b.bdm_code} · ${b.territory})`;
          elBdmSelect.appendChild(opt);
        });
        bdmListPopulated = true;
      }
      renderCounts(data.counts, data.date);
      renderFeed(data.visits);
    } catch {
      elFeed.innerHTML = `<div class="card"><p class="banner banner-red" style="margin:0;">Could not load live board snapshot. Retrying every 5s.</p></div>`;
    }
  }

  function connectStream() {
    if (!window.EventSource) {
      setStreamState(false, "Stream unavailable — polling every 5s");
      return;
    }
    try {
      es = new EventSource("/api/events");
      es.addEventListener("connected", () => {
        setStreamState(true, "Live connected (SSE)");
      });
      es.addEventListener("visit_saved", () => {
        fetchBoard();
      });
      es.onerror = () => {
        setStreamState(false, "Stream dropped — polling every 5s");
      };
    } catch {
      setStreamState(false, "Stream dropped — polling every 5s");
    }
  }

  elBdmSelect.addEventListener("change", () => {
    bdmFilter = elBdmSelect.value;
    fetchBoard();
  });

  document.querySelectorAll("#filter-status-chips [data-status]").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll("#filter-status-chips .chip").forEach((c) => c.classList.remove("active"));
      btn.classList.add("active");
      statusFilter = btn.getAttribute("data-status") || "";
      fetchBoard();
    });
  });

  fetchBoard();
  connectStream();
})();
