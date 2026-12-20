/* Read-only Live Board — SSE with automatic 5-second polling fallback + in-memory DEMO replay. */
(function () {
  "use strict";

  const POLL_MS = 5000;
  let bdmFilter = "";
  let statusFilter = "";
  let pollTimer = null;
  let es = null;
  let bdmListPopulated = false;
  let currentDate = deviceDateISO();
  let realVisits = [];
  let demoEvents = [];
  let demoActive = false;

  const elBadge = document.getElementById("stream-badge");
  const elDemoBadge = document.getElementById("demo-badge");
  const elDemoBanner = document.getElementById("demo-banner");
  const elBtnDemoStart = document.getElementById("btn-demo-start");
  const elBtnDemoStop = document.getElementById("btn-demo-stop");
  const elDateBadge = document.getElementById("live-date-badge");
  const elCounts = document.getElementById("live-counts");
  const elNote = document.getElementById("live-tally-note");
  const elBdmSelect = document.getElementById("filter-bdm");
  const elFeed = document.getElementById("live-feed");

  function deviceDateISO() {
    // Business day is India time (IST), independent of the phone's timezone.
    try {
      return new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Kolkata" }).format(new Date());
    } catch (e) {
      const d = new Date(Date.now() + (330 + new Date().getTimezoneOffset()) * 60000);
      return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
    }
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
    return `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;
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

  function setDemoUi(on) {
    demoActive = on;
    elDemoBadge.classList.toggle("hidden", !on);
    elDemoBanner.classList.toggle("hidden", !on);
    elBtnDemoStop.classList.toggle("hidden", !on);
    elBtnDemoStart.classList.toggle("hidden", on);
  }

  function renderCounts(c, dateStr) {
    elDateBadge.textContent = dateStr;
    elNote.textContent = demoEvents.length
      ? `Counts show ${realVisits.length} real DB visit(s) saved today (${dateStr}); DEMO sample rows excluded.`
      : `Counts visits saved today (${dateStr}, India time).`;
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

  function renderFeed() {
    const combined = [...demoEvents, ...realVisits];
    if (!combined.length) {
      elFeed.innerHTML = `<div class="kp-sheet" role="status">
        <div class="kp-sec" style="text-align:center;padding:28px 18px;">
          <svg width="36" height="36" viewBox="0 0 24 24" fill="none" stroke="var(--kp-muted)" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" style="margin-bottom:8px;"><rect x="3" y="4" width="18" height="16" rx="2"/><path d="M7 9h10M7 13h6"/></svg>
          <p style="margin:0;font-weight:600;color:var(--kp-ink);">No visits saved yet today</p>
          <p class="muted" style="margin:6px 0 0;">Saved counter visits appear here live. Use <strong>Try sample replay</strong> above to preview sample rows without touching the database.</p>
        </div>
      </div>`;
      return;
    }

    elFeed.innerHTML = `<div class="live-list">
      ${combined
        .map((v) => {
          const isDemo = Boolean(v.demo);
          const demoChip = isDemo ? `<span class="pill demo-badge">DEMO</span>` : "";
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
          return `<article class="card live-row ${isDemo ? "demo-row" : ""}">
            <div class="inline-row" style="flex-wrap:wrap;gap:6px;">
              <div>
                <strong class="live-outlet">${esc(v.outlet_name)}</strong>
                <span class="muted">(${esc(v.outlet_code)})</span>
              </div>
              <span class="pill pill-slate">${esc(fmtTime(v.saved_at))} · ${fmtDur(v.duration_seconds)}</span>
            </div>
            <p class="muted" style="margin:4px 0 6px;">${esc(v.bdm_name)} (${esc(v.bdm_code)} · ${esc(v.territory)}) · ${esc(v.outlet_type)}</p>
            <div class="tag-row" style="margin-top:0;">
              ${demoChip}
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
      realVisits = data.visits || [];
      renderCounts(data.counts, data.date);
      renderFeed();
    } catch {
      elFeed.innerHTML = `<div class="card"><p class="banner banner-red" style="margin:0;">Could not load live board snapshot. Retrying every 5s.</p></div>`;
    }
  }

  function connectStream() {
    if (!window.EventSource) {
      setStreamState(false, "Refreshing every 5s");
      return;
    }
    try {
      es = new EventSource("/api/events");
      es.addEventListener("connected", () => {
        setStreamState(true, "Live updates on");
      });
      es.addEventListener("visit_saved", (ev) => {
        try {
          const data = JSON.parse(ev.data || "{}");
          if (data.demo) {
            if (!demoEvents.some((x) => x.client_visit_id === data.client_visit_id)) {
              demoEvents.unshift(data);
            }
            setDemoUi(true);
            renderCounts(
              {
                total: realVisits.length,
                verified: realVisits.filter((x) => x.checkin_status === "verified").length,
                location_ambiguous: realVisits.filter((x) => x.checkin_status === "location_ambiguous").length,
                unverifiable: realVisits.filter((x) => x.checkin_status === "unverifiable").length,
                completed: realVisits.filter((x) => x.outcome_status === "completed").length,
                attempts: realVisits.filter((x) => x.outcome_status !== "completed").length,
                collected_rs: realVisits.reduce((a, x) => a + Number(x.collected_amount_rs || 0), 0),
                next_order_units: realVisits.reduce((a, x) => a + Number(x.next_order_units || 0), 0),
              },
              currentDate
            );
            renderFeed();
            return;
          }
        } catch {}
        fetchBoard();
      });
      es.onerror = () => {
        setStreamState(false, "Reconnecting — refreshing every 5s");
      };
      window.addEventListener("beforeunload", () => {
        try {
          if (es) es.close();
        } catch {}
      });
    } catch {
      setStreamState(false, "Reconnecting — refreshing every 5s");
    }
  }

  elBtnDemoStart.addEventListener("click", async () => {
    demoEvents = [];
    setDemoUi(true);
    try {
      await fetch("/api/live-board/demo/start", { method: "POST" });
    } catch {}
  });

  elBtnDemoStop.addEventListener("click", async () => {
    try {
      await fetch("/api/live-board/demo/stop", { method: "POST" });
    } catch {}
    demoEvents = [];
    setDemoUi(false);
    fetchBoard();
  });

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
