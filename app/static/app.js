/* The Counter Conversation — v1.1 responsive mobile-first JS (NO service worker).
 * Phone (<600px): single-pane unchanged.
 * Tablet (600-1023px) & Desktop (>=1024px): two-pane (beat left, detail right).
 * Offline means: already-loaded page keeps working; drafts & queued visits survive reload.
 */
(function () {
  "use strict";

  const LS_BDM = "cc_last_bdm";
  const LS_OUTBOX = "cc_outbox_visits";
  const LS_BEAT = (bc) => `cc_beat_${bc}`;
  const LS_BRIEF = (oc) => `cc_brief_${oc}`;
  const LS_DRAFT = (bc, oc) => `cc_draft_${bc}_${oc}`;

  const state = {
    view: "bdms", // bdms | beat | brief | visit | saved
    asOfDate: "2026-07-31",
    bdmCode: null,
    bdmInfo: null,
    beatData: null,
    includeAll: false,
    beatFilter: "all", // all | slipping | revisit | duplicates
    searchQuery: "",
    selectedOutletCode: null,
    brief: null,
    draft: null,
    timerHandle: null,
    searchDebounce: null,
    briefSeq: 0,
    toastTimer: null,
    sse: null,
    sseConnected: false,
    sseLabel: "Connecting live updates…",
    pollTimer: null,
  };

  const elToast = document.getElementById("toast");

  function showToast(msg) {
    if (!elToast) return;
    elToast.textContent = msg;
    elToast.classList.remove("hidden");
    if (state.toastTimer) clearTimeout(state.toastTimer);
    state.toastTimer = setTimeout(() => elToast.classList.add("hidden"), 2800);
  }

  function vibrateShort() {
    try {
      if (navigator.vibrate) navigator.vibrate(40);
    } catch {}
  }

  function skeletonHtml(count = 3) {
    return Array.from({ length: count })
      .map(
        () => `<div class="card skeleton-card" aria-hidden="true">
                 <div class="skel skel-lg"></div>
                 <div class="skel"></div>
                 <div class="skel skel-sm"></div>
               </div>`
      )
      .join("");
  }

  function renderProgressRing(done, target) {
    const t = Math.max(1, Number(target || 7));
    const d = Math.max(0, Number(done || 0));
    const pct = Math.min(1, d / t);
    const r = 24;
    const circ = 2 * Math.PI * r;
    const offset = circ * (1 - pct);
    return `<div class="progress-ring-wrap" role="img" aria-label="Top ${t} cleared: ${d} of ${t} shops completed today">
      <svg width="60" height="60" viewBox="0 0 60 60">
        <circle cx="30" cy="30" r="${r}" fill="none" stroke="var(--kp-hairline)" stroke-width="5"/>
        <circle cx="30" cy="30" r="${r}" fill="none" stroke="var(--kp-olive)" stroke-width="5"
          stroke-linecap="round" stroke-dasharray="${circ.toFixed(1)}" stroke-dashoffset="${offset.toFixed(1)}"
          transform="rotate(-90 30 30)"/>
      </svg>
      <span class="progress-ring-label tabular">${d}/${t}</span>
    </div>`;
  }

  function renderNeighbourMap(nm) {
    if (!nm) return "";
    if (!nm.has_coords) {
      const noCoordPeers = (nm.neighbours || [])
        .map(
          (n) =>
            `<li><strong>${esc(n.outlet_name)}</strong> (${esc(n.outlet_code)}) — ${
              n.relation === "paired_duplicate" ? "possible duplicate (name + phone match)" : "nearby"
            }, no GPS coordinates</li>`
        )
        .join("");
      return `<div class="card">
        <p class="section-label">Neighbour mini-map (${Number(nm.radius_m || 50)} m radius)</p>
        <div class="banner banner-slate" style="margin:6px 0 0;">
          <strong>No GPS coordinates on file</strong> for ${esc(nm.self.outlet_code)}. Cannot draw a coordinate mini-map — check-in stays <em>unverifiable</em> or <em>location_ambiguous</em> if paired.
        </div>
        ${noCoordPeers ? `<ul class="muted" style="margin:8px 0 0;padding-left:18px;">${noCoordPeers}</ul>` : ""}
      </div>`;
    }

    const rMeters = Number(nm.radius_m || 50);
    const W = 360;
    const H = 200;
    const cx = W / 2;
    const cy = H / 2;
    const maxRpx = 68;
    const scale = maxRpx / rMeters;

    const peerEls = (nm.neighbours || []).map((n, i) => {
      if (!n.has_coords) return "";
      let dx = Number(n.dx_m || 0) * scale;
      let dy = -Number(n.dy_m || 0) * scale; // SVG y grows down
      const isZero = Number(n.distance_m || 0) === 0;
      if (isZero) {
        // Offset visually down-right so overlapping 0.0 m pins never touch center label (above)
        const ang = (i * 0.85) + 0.52;
        dx = Math.cos(ang) * 22;
        dy = Math.sin(ang) * 22;
      }
      const px = Math.max(24, Math.min(W - 24, cx + dx));
      const py = Math.max(22, Math.min(H - 22, cy + dy));
      const distLbl = isZero ? "0.0 m (same pin)" : `${Number(n.distance_m).toFixed(1)} m`;
      const anchor = px >= cx ? "start" : "end";
      const tx = px + (px >= cx ? 10 : -10);
      return `<line x1="${cx}" y1="${cy}" x2="${px.toFixed(1)}" y2="${py.toFixed(1)}" stroke="var(--ochre)" stroke-width="1.5" stroke-dasharray="3 2"/>
              <circle cx="${px.toFixed(1)}" cy="${py.toFixed(1)}" r="6" fill="var(--ochre)" stroke="var(--ink)" stroke-width="1.5"/>
              <text x="${tx.toFixed(1)}" y="${(py + 3).toFixed(1)}" text-anchor="${anchor}" font-size="10" font-weight="700" class="svg-axis-ink">${esc(n.outlet_code)}: ${distLbl}</text>`;
    });

    const listNote = (nm.neighbours || []).length
      ? (nm.neighbours || [])
          .map((n) => `<li><strong>${esc(n.outlet_code)}</strong> (${esc(n.outlet_name)}) — ${n.distance_m == null ? "no coords" : `${Number(n.distance_m).toFixed(1)} m`}</li>`)
          .join("")
      : "";

    return `<div class="card">
      <p class="section-label">Neighbour mini-map (${rMeters} m radius)</p>
      <div class="minimap-wrap">
        <svg viewBox="0 0 ${W} ${H}" class="minimap-svg" role="img" aria-label="Inline coordinate map showing ${esc(nm.self.outlet_code)} and neighbours within ${rMeters} metres">
          <circle cx="${cx}" cy="${cy}" r="${maxRpx}" fill="var(--primary)" fill-opacity="0.14" stroke="var(--accent-ink)" stroke-width="1.5" stroke-dasharray="5 4"/>
          <text x="${cx}" y="${cy - maxRpx - 8}" text-anchor="middle" font-size="10" font-weight="700" class="svg-axis-muted">${rMeters} m radius</text>
          <text x="${W - 8}" y="${H - 6}" text-anchor="end" font-size="9" class="svg-axis-muted">N ↑</text>
          ${peerEls.join("")}
          <circle cx="${cx}" cy="${cy}" r="7" fill="var(--primary)" stroke="var(--ink)" stroke-width="2"/>
          <text x="${cx}" y="${cy - 14}" text-anchor="middle" font-size="10" font-weight="800" class="svg-axis-ink">${esc(nm.self.outlet_code)} (this outlet)</text>
        </svg>
      </div>
      ${
        listNote
          ? `<ul class="muted" style="margin:8px 0 0;padding-left:18px;">${listNote}</ul>`
          : `<p class="muted" style="margin:6px 0 0;">No other outlets within ${rMeters} m of this pin.</p>`
      }
    </div>`;
  }

  const elShell = document.getElementById("shell");
  const elList = document.getElementById("pane-list");
  const elDetail = document.getElementById("pane-detail");
  const elTitle = document.getElementById("page-title");
  const elSub = document.getElementById("page-subtitle");
  const elAsof = document.getElementById("asof-badge");
  const elBack = document.getElementById("btn-back");
  const elFooter = document.getElementById("sticky-footer");
  const elSyncBanner = document.getElementById("sync-banner");
  const elSyncText = document.getElementById("sync-text");
  const elBtnSync = document.getElementById("btn-sync");

  function isWide() {
    return window.innerWidth >= 900;
  }

  function setView(v) {
    state.view = v;
    elShell.setAttribute("data-view", v);
  }

  function esc(v) {
    return String(v == null ? "" : v)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function inrShort(val) {
    const n = Number(val || 0);
    if (n <= 0) return "Rs 0";
    if (n >= 1e7) return `Rs ${(n / 1e7).toFixed(2)} Cr`;
    if (n >= 1e5) return `Rs ${(n / 1e5).toFixed(1)}L`;
    return `Rs ${Math.round(n).toLocaleString("en-IN")}`;
  }

  function bucketLabel(b) {
    const map = {
      sharp_drop: ["Sharp drop", "pill-red"],
      missed_last_month: ["Missed month", "pill-red"],
      mild_drop: ["Softening", "pill-amber"],
      lapsed_2m_plus: ["Lapsed 2m+", "pill-amber"],
      volatile_or_sliding: ["Volatile", "pill-amber"],
      steady_active: ["Steady", "pill-green"],
      never_billed: ["Never billed", "pill-slate"],
    };
    return map[b] || [b || "—", "pill-slate"];
  }

  function deviceDateISO() {
    // Business day is India time (IST), independent of the phone's timezone.
    try {
      return new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Kolkata" }).format(new Date());
    } catch (e) {
      const d = new Date(Date.now() + (330 + new Date().getTimezoneOffset()) * 60000);
      return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
    }
  }

  function uuid() {
    if (window.crypto && crypto.randomUUID) return crypto.randomUUID();
    return "cv-" + Date.now() + "-" + Math.random().toString(16).slice(2, 10);
  }

  function formatMMSS(sec) {
    const s = Math.max(0, Math.round(sec || 0));
    const m = Math.floor(s / 60);
    const r = s % 60;
    return `${String(m).padStart(2, "0")}:${String(r).padStart(2, "0")}`;
  }

  function formatDuration(sec) {
    const s = Math.max(0, Math.round(sec || 0));
    const m = Math.floor(s / 60);
    const r = s % 60;
    return m > 0 ? `${m}m ${String(r).padStart(2, "0")}s` : `${r}s`;
  }

  function getLS(key, fallback = null) {
    try {
      const raw = localStorage.getItem(key);
      return raw ? JSON.parse(raw) : fallback;
    } catch {
      return fallback;
    }
  }

  function setLS(key, val) {
    try {
      localStorage.setItem(key, JSON.stringify(val));
    } catch {
      /* ignore quota error */
    }
  }

  function delLS(key) {
    try {
      localStorage.removeItem(key);
    } catch {}
  }

  function getOutbox() {
    const val = getLS(LS_OUTBOX, []);
    return Array.isArray(val) ? val : [];
  }

  function setOutbox(arr) {
    setLS(LS_OUTBOX, arr);
    renderSyncBanner();
  }

  function renderSyncBanner() {
    const q = getOutbox();
    if (!q.length && navigator.onLine) {
      elSyncBanner.classList.add("hidden");
      return;
    }
    elSyncBanner.classList.remove("hidden");
    if (!q.length && !navigator.onLine) {
      elSyncText.textContent = "Offline — already-loaded screens keep working; visits will queue locally.";
      elBtnSync.classList.add("hidden");
    } else {
      elSyncText.textContent = `Offline queue: ${q.length} visit${q.length > 1 ? "s" : ""} waiting to sync`;
      elBtnSync.classList.remove("hidden");
    }
  }

  async function flushOutbox() {
    const q = getOutbox();
    if (!q.length) return;
    elBtnSync.disabled = true;
    const remaining = [];
    let synced = 0;
    for (const payload of q) {
      try {
        const res = await fetch("/api/visits", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        });
        if (res.ok) synced += 1;
        else remaining.push(payload);
      } catch {
        remaining.push(payload);
      }
    }
    setOutbox(remaining);
    elBtnSync.disabled = false;
    if (synced > 0 && state.bdmCode && state.view !== "bdms") {
      loadBeat(state.bdmCode, state.includeAll, state.searchQuery, true);
    }
  }

  elBtnSync.addEventListener("click", flushOutbox);
  window.addEventListener("online", () => {
    renderSyncBanner();
    flushOutbox();
  });
  window.addEventListener("offline", renderSyncBanner);

  function setHeader(title, sub, showBack) {
    elTitle.textContent = title;
    elSub.textContent = sub;
    elAsof.textContent = `As of ${state.asOfDate}`;
    elBack.classList.toggle("hidden", !showBack);
  }

  function setPrimaryCta(html, onBind) {
    const slot = elDetail.querySelector(".detail-inline-cta");
    elFooter.innerHTML = "";
    elFooter.classList.add("hidden");
    if (slot) slot.innerHTML = "";
    if (!html) return;

    if (isWide() && slot) {
      slot.innerHTML = html;
      if (onBind) onBind(slot);
    } else {
      elFooter.classList.remove("hidden");
      elFooter.innerHTML = html;
      if (onBind) onBind(elFooter);
    }
  }

  function stopTimer() {
    if (state.timerHandle) {
      clearInterval(state.timerHandle);
      state.timerHandle = null;
    }
  }

  function stopSearchDebounce() {
    if (state.searchDebounce) {
      clearTimeout(state.searchDebounce);
      state.searchDebounce = null;
    }
  }

  function renderEmptyDetail() {
    elDetail.innerHTML = `
      <div class="empty-detail">
        <p class="section-label" style="color:var(--ink);">Select an outlet from the beat list</p>
        <p class="muted" style="margin-top:6px;">Open any stop on the left to review its brief, 6-month trend, check-in status, and 5-item checklist here.</p>
      </div>`;
  }

  elBack.addEventListener("click", () => {
    stopTimer();
    if (state.view === "visit" && state.brief) {
      renderBrief(state.brief, false);
    } else if (state.view === "saved" && state.bdmCode) {
      state.selectedOutletCode = null;
      loadBeat(state.bdmCode, state.includeAll, state.searchQuery, false);
    } else if (state.view === "brief" && state.bdmCode) {
      if (isWide()) {
        loadBdms();
      } else {
        loadBeat(state.bdmCode, state.includeAll, state.searchQuery, false);
      }
    } else if (state.view === "beat") {
      loadBdms();
    }
  });

  // ---- S1: Pick BDM ----
  async function loadBdms() {
    stopTimer();
    stopSearchDebounce();
    state.selectedOutletCode = null;
    state.brief = null;
    setView("bdms");
    setHeader("Counter Conversation", "Pick your name to open today's beat", false);
    setPrimaryCta("");
    elDetail.innerHTML = "";
    elList.innerHTML = skeletonHtml(4);
    try {
      const res = await fetch("/api/bdms");
      if (!res.ok) throw new Error("Failed to load BDMs");
      const data = await res.json();
      state.asOfDate = data.as_of_date;
      elAsof.textContent = `As of ${state.asOfDate}`;
      renderBdms(data.bdms);
    } catch {
      elList.innerHTML = `
        <div class="banner banner-red">
          <strong>Cannot reach server.</strong> Check connection and try again.
          <button id="btn-retry-bdms" class="btn btn-secondary mt-8" type="button">Retry</button>
        </div>`;
      const rb = document.getElementById("btn-retry-bdms");
      if (rb) rb.addEventListener("click", loadBdms);
    }
  }

  async function loadWelcomeMetrics() {
    try {
      const [ovRes, otRes] = await Promise.all([
        fetch("/api/analytics/overview"),
        fetch("/api/analytics/outlets"),
      ]);
      if (!ovRes.ok || !otRes.ok) return;
      const ov = await ovRes.json();
      const ot = await otRes.json();
      const k = ov.kpis;
      const c = ot.correlations.all_nonburst;
      const elAct = document.getElementById("kp-stat-active");
      const elTop = document.getElementById("kp-stat-top20");
      const elCor = document.getElementById("kp-stat-corr");
      if (elAct) elAct.textContent = `${k.active_first_month} → ${k.active_latest_month}`;
      if (elTop) elTop.textContent = `${k.top20_share_pct}%`;
      if (elCor) {
        elCor.textContent =
          Math.abs(c.pearson_r) < 0.15
            ? "Visits barely follow value"
            : `Visit-value link: ${c.pearson_r > 0 ? "positive" : "negative"}`;
        elCor.title = `Old-log correlation across ${c.n} outlets (excl. bursts): Pearson ${c.pearson_r.toFixed(4)}, Spearman ${c.spearman_rho.toFixed(4)}`;
      }
    } catch {}
  }

  function renderBdms(bdms) {
    setHeader("KadaiPulse", "The Counter Conversation", false);
    const last = getLS(LS_BDM);
    const ordered = [...bdms].sort((a, b) => (a.bdm_code === last ? -1 : b.bdm_code === last ? 1 : 0));
    const cards = ordered
      .map((b) => {
        const pinned = b.bdm_code === last;
        const donePill = b.done_today ? `<span class="kp-badge kp-badge-olive">${b.done_today} saved</span>` : "";
        const revPill = b.revisit_today ? `<span class="kp-badge kp-badge-ochre">${b.revisit_today} revisit</span>` : "";
        return `
          <button class="bdm-btn ${pinned ? "pinned" : ""}" data-bdm="${esc(b.bdm_code)}" type="button">
            <span>
              <span class="bdm-name">${esc(b.bdm_name)}${pinned ? " · Last used" : ""}</span>
              <span class="bdm-meta">${esc(b.bdm_code)} · ${esc(b.territory)} · ${b.total_beat_entries} shops</span>
            </span>
            ${
              donePill || revPill
                ? `<span style="display:flex;flex-direction:column;gap:4px;align-items:flex-end;">${donePill}${revPill}</span>`
                : ""
            }
          </button>`;
      })
      .join("");
    elList.innerHTML = `
      <section class="kp-welcome" aria-label="Welcome">
        <div class="kp-welcome-hero">
          <h2 class="kp-welcome-title">Plan your shop visits in seconds</h2>
          <p class="kp-welcome-lead">See which accounts need attention today, what was promised last time, and what to say at the counter.</p>
          <div class="kp-welcome-actions">
            <button type="button" id="btn-open-bdm002" class="kp-btn-primary">Open BDM002's beat</button>
            <a href="/live" class="kp-btn-quiet">Live board</a>
          </div>
        </div>
      </section>
      <section class="kp-sheet" style="margin-bottom:14px;" aria-label="How a visit flows">
        <div class="kp-sec" style="padding:12px 16px;">
          <p class="kp-eyebrow" style="margin:0;">How a visit flows</p>
        </div>
        <div class="kp-steps-strip" style="border-bottom:none;">
          <div class="kp-step-cell"><strong>1. Location</strong>Check in honestly (or mark unverifiable)</div>
          <div class="kp-step-cell"><strong>2. Conversation</strong>5-item shop checklist &amp; promise</div>
          <div class="kp-step-cell"><strong>3. Save</strong>Auto timer, receipt &amp; next stop</div>
        </div>
      </section>
      <section class="kp-sheet" style="margin-bottom:14px;" aria-label="What the data shows">
        <div class="kp-sec" style="padding:12px 16px;">
          <p class="kp-eyebrow" style="margin:0;">What the cleaned data shows</p>
        </div>
        <div class="kp-welcome-stats">
          <div class="kp-wstat">
            <span class="kp-wstat-val" id="kp-stat-active">—</span>
            <span class="kp-wstat-lbl">Active shops (Feb → Jul)</span>
          </div>
          <div class="kp-wstat">
            <span class="kp-wstat-val" id="kp-stat-top20">—</span>
            <span class="kp-wstat-lbl">Top 20% revenue share</span>
          </div>
          <div class="kp-wstat">
            <span class="kp-wstat-val" id="kp-stat-corr" style="font-size:15px;">—</span>
            <span class="kp-wstat-lbl">Old log, not verified</span>
          </div>
        </div>
      </section>
      <p class="kp-picker-heading">Pick your name to open today's beat (no password required)</p>
      <div class="bdm-grid">${cards}</div>
    `;
    const b2 = document.getElementById("btn-open-bdm002");
    if (b2) {
      b2.addEventListener("click", () => {
        setLS(LS_BDM, "BDM002");
        state.includeAll = false;
        state.beatFilter = "all";
        state.searchQuery = "";
        state.selectedOutletCode = null;
        loadBeat("BDM002", false, "", false, "all");
      });
    }
    elList.querySelectorAll("[data-bdm]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const code = btn.getAttribute("data-bdm");
        setLS(LS_BDM, code);
        state.includeAll = false;
        state.beatFilter = "all";
        state.searchQuery = "";
        state.selectedOutletCode = null;
        loadBeat(code, false, "", false, "all");
      });
    });
    loadWelcomeMetrics();
  }

  // ---- S2: Today's Beat ----
  async function loadBeat(bdmCode, includeAll = false, q = "", keepDetail = false, filter = state.beatFilter) {
    if (!keepDetail) {
      stopTimer();
      setView("beat");
      setPrimaryCta("");
      renderEmptyDetail();
    }
    state.bdmCode = bdmCode;
    state.includeAll = includeAll;
    state.searchQuery = q;
    state.beatFilter = filter || "all";
    if (!state.beatData || !keepDetail) {
      elList.innerHTML = skeletonHtml(3);
    }

    const qs = new URLSearchParams({
      limit: "7",
      include_all: includeAll ? "true" : "false",
      q: q || "",
      date: deviceDateISO(),
      filter: state.beatFilter,
    });
    try {
      const res = await fetch(`/api/bdms/${encodeURIComponent(bdmCode)}/beat?${qs.toString()}`);
      if (!res.ok) throw new Error("beat failed");
      const data = await res.json();
      if (state.bdmCode !== bdmCode || state.view === "bdms") return;
      if (!keepDetail && state.view !== "beat") return;
      state.asOfDate = data.as_of_date;
      state.bdmInfo = data.bdm;
      state.beatData = data;
      if (!q && !includeAll) setLS(LS_BEAT(bdmCode), data);
      renderBeat(data, false, keepDetail);
    } catch {
      if (state.bdmCode !== bdmCode || state.view === "bdms") return;
      if (!keepDetail && state.view !== "beat") return;
      const cached = getLS(LS_BEAT(bdmCode));
      if (cached) {
        state.beatData = cached;
        state.bdmInfo = cached.bdm;
        renderBeat(cached, true, keepDetail);
      } else {
        elList.innerHTML = `
          <div class="banner banner-red">
            <strong>Offline</strong> and no cached beat found for ${esc(bdmCode)}.
            <button id="btn-retry-beat" class="btn btn-secondary mt-8" type="button">Retry</button>
          </div>`;
        const rb = document.getElementById("btn-retry-beat");
        if (rb) rb.addEventListener("click", () => loadBeat(bdmCode, includeAll, q, keepDetail));
      }
    }
  }

  function isReboundOutlet(o) {
    const prev = Number(o.val_prev_month || 0);
    const last = Number(o.val_last_month || 0);
    const jump = prev > 0 && last / prev > 2.0;
    return (o.score_bucket === "volatile_or_sliding" && jump) || (prev > 0 && last / prev > 2.0 && String(o.counter_reason || "").toLowerCase().includes("steady"));
  }

  function formatCounterReason(o, asOfDate) {
    if (isReboundOutlet(o)) {
      const mo = (asOfDate || "2026-07-31").slice(0, 7);
      const y = Number(mo.slice(0, 4)), m = Number(mo.slice(5, 7));
      const pm = m === 1 ? `${y - 1}-12` : `${y}-${String(m - 1).padStart(2, "0")}`;
      return `Rebounded to ${inrShort(o.val_last_month)} in ${mo} after ${inrShort(o.val_prev_month)} in ${pm} — what changed?`;
    }
    return o.counter_reason;
  }

  function renderBeat(data, fromCache, keepDetail = false) {
    if (!keepDetail || state.view === "beat") {
      setHeader(
        `${data.bdm.bdm_name} · ${data.bdm.territory}`,
        data.include_all
          ? `Showing ${data.showing_count} of ${data.total_in_territory} outlets`
          : `Today's Top ${data.showing_count} of ${data.total_in_territory}`,
        true
      );
    }

    const outboxCodes = new Set(getOutbox().filter((x) => x.bdm_code === data.bdm.bdm_code).map((x) => x.outlet_code));

    const maxScore = Math.max(1, ...data.outlets.map((x) => Number(x.priority_score || 0)));
    const cards = data.outlets
      .map((o) => {
        const rebound = isReboundOutlet(o);
        const [bTxt, bCls] = rebound ? ["Rebounded", "kp-badge-ochre"] : kpBucketBadge(o.score_bucket);
        const stripe =
          o.score_bucket === "sharp_drop" || o.score_bucket === "missed_last_month"
            ? "stripe-brick"
            : o.score_bucket === "mild_drop" || o.score_bucket === "volatile_or_sliding" || o.score_bucket === "lapsed_2m_plus"
              ? "stripe-ochre"
              : o.score_bucket === "steady_active"
                ? "stripe-olive"
                : "stripe-muted";
        const queued = outboxCodes.has(o.outlet_code);
        let statusCls = "";
        // Max 2 chips total per row: status chip (or fallback tag) + 1 bucket label
        let chip2 = "";
        if (queued) {
          chip2 = `<span class="kp-badge kp-badge-ochre">Queued</span>`;
        } else if (o.today_status === "Done") {
          statusCls = "is-done";
          chip2 = `<span class="kp-badge kp-badge-olive">Done today</span>`;
        } else if (o.today_status === "Revisit") {
          chip2 = `<span class="kp-badge kp-badge-ochre">Revisit</span>`;
        } else if (o.pair_display_note) {
          chip2 = `<span class="kp-badge kp-badge-ochre">Shared</span>`;
        } else if (o.coords_flag !== "valid") {
          chip2 = `<span class="kp-badge kp-badge-tint">No GPS</span>`;
        }
        const selectedCls = state.selectedOutletCode === o.outlet_code ? "selected" : "";
        const barPct = Math.round((Number(o.priority_score || 0) / maxScore) * 100);
        const reasonTxt = formatCounterReason(o, data.as_of_date);
        return `
          <button class="kp-beat-row ${stripe} ${statusCls} ${selectedCls}" data-outlet="${esc(o.outlet_code)}" type="button">
            <div class="kp-br-top">
              <p class="kp-br-name"><span class="kp-br-rank">#${o.rank_in_bdm}</span>${esc(o.outlet_name)} <span class="kp-br-code">${esc(o.outlet_code)}</span></p>
              <span class="kp-br-score"><span class="kp-score-bar" aria-hidden="true"><span class="kp-score-fill" style="width:${barPct}%;"></span></span>${Number(o.priority_score).toFixed(1)}</span>
            </div>
            <p class="kp-br-reason">${esc(reasonTxt)}</p>
            <div class="kp-br-foot">
              <span class="kp-badge ${bCls}">${esc(bTxt)}</span>
              ${chip2}
            </div>
          </button>`;
      })
      .join("");

    const cacheBanner = fromCache
      ? `<div class="banner banner-amber"><strong>Offline:</strong> showing last saved beat. Visits stay queued on this device.</div>`
      : "";

    const toggleBtn = !data.include_all
      ? `<button id="btn-show-all" class="kp-btn-quiet mt-12" style="width:100%;" type="button">Show all ${data.total_in_territory} outlets</button>`
      : `<button id="btn-show-top" class="kp-btn-quiet mt-12" style="width:100%;" type="button">Back to Top 7</button>`;

    const tally = data.day_tally || {
      date: deviceDateISO(),
      done: 0,
      attempts: 0,
      collected_rs: 0,
      next_order_units: 0,
    };
    const prog = data.beat_progress || { done_distinct: tally.done, target: Math.min(7, data.total_in_territory || 7) };
    const tallyHtml = `
      <div class="kp-beat-summary" id="day-tally" role="region" aria-label="Beat progress and saved visits tally">
        <div class="kp-beat-top">
          <div class="kp-ring-col">
            ${renderProgressRing(prog.done_distinct, prog.target)}
            <span class="kp-ring-caption">Top ${prog.target} cleared</span>
          </div>
          <div class="kp-tally-col">
            <p class="kp-tally-title">Saved today (all visits)</p>
            <div class="kp-tally-mini">
              <span class="kp-tm-item"><span>Completed</span><strong>${tally.done}</strong></span>
              <span class="kp-tm-item"><span>Attempts</span><strong>${tally.attempts}</strong></span>
              <span class="kp-tm-item"><span>Collected</span><strong>${esc(inrShort(tally.collected_rs))}</strong></span>
              <span class="kp-tm-item"><span>Order units</span><strong>${tally.next_order_units}</strong></span>
            </div>
          </div>
        </div>
        <div class="kp-beat-meta-row">
          <span id="beat-stream-status" class="tally-stream-note ${state.sseConnected ? "ok" : "warn"}" role="status" aria-live="polite">${esc(state.sseLabel)}</span>
          <span>India date: ${esc(tally.date)}</span>
        </div>
      </div>`;

    const filterChips = [
      ["all", "All"],
      ["slipping", "Slipping"],
      ["revisit", "Revisit"],
      ["duplicates", "Duplicates"],
    ]
      .map(
        ([k, lbl]) =>
          `<button type="button" class="kp-seg-btn ${state.beatFilter === k ? "active" : ""}" data-beat-filter="${k}">${lbl}</button>`
      )
      .join("");

    const fuList = data.follow_ups_due || [];
    const fuHtml = fuList.length
      ? `<div class="kp-fu-box" id="follow-ups-due" role="region" aria-label="Follow-ups due">
           <div class="kp-fu-head">Follow-ups due (${fuList.length}) — tap to review</div>
           ${fuList
             .map(
               (f) => `<button type="button" class="kp-fu-row" data-followup-outlet="${esc(f.outlet_code)}">
                 <span><strong>${esc(f.outlet_name)}</strong> (${esc(f.outlet_code)})</span>
                 <span class="kp-badge kp-badge-ochre">${esc(f.status)}</span>
               </button>`
             )
             .join("")}
         </div>`
      : "";

    elList.innerHTML = `
      ${cacheBanner}
      ${fuHtml}
      ${tallyHtml}
      <input id="beat-search" class="search-input" type="search" aria-label="Search outlets by name, code, or type" placeholder="Search name, code, or type" value="${esc(state.searchQuery)}">
      <div class="kp-seg" role="group" aria-label="Filter beat outlets">${filterChips}</div>
      ${
        cards
          ? `<div class="kp-beat-list">${cards}</div>`
          : `<div class="kp-sheet mt-12"><div class="kp-sec"><p style="margin:0;color:var(--kp-muted);font-size:14px;">No outlets match this filter or search.</p></div></div>`
      }
      ${toggleBtn}
    `;

    elList.querySelectorAll("[data-followup-outlet]").forEach((btn) => {
      btn.addEventListener("click", () => openBrief(btn.getAttribute("data-followup-outlet")));
    });

    elList.querySelectorAll("[data-beat-filter]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const f = btn.getAttribute("data-beat-filter");
        loadBeat(state.bdmCode, state.includeAll, state.searchQuery, isWide() && state.selectedOutletCode != null, f);
      });
    });

    elList.querySelectorAll("[data-outlet]").forEach((btn) => {
      btn.addEventListener("click", () => {
        stopSearchDebounce();
        openBrief(btn.getAttribute("data-outlet"));
      });
    });

    const inp = document.getElementById("beat-search");
    inp.addEventListener("input", () => {
      stopSearchDebounce();
      state.searchDebounce = setTimeout(() => {
        state.searchDebounce = null;
        if (state.view !== "bdms") loadBeat(state.bdmCode, state.includeAll, inp.value.trim(), isWide() && state.selectedOutletCode != null);
      }, 260);
    });

    const btnAll = document.getElementById("btn-show-all");
    if (btnAll) btnAll.addEventListener("click", () => loadBeat(state.bdmCode, true, "", isWide() && state.selectedOutletCode != null, "all"));
    const btnTop = document.getElementById("btn-show-top");
    if (btnTop) btnTop.addEventListener("click", () => loadBeat(state.bdmCode, false, "", isWide() && state.selectedOutletCode != null, "all"));
  }

  function highlightSelectedCard() {
    elList.querySelectorAll("[data-outlet]").forEach((btn) => {
      const active = btn.getAttribute("data-outlet") === state.selectedOutletCode;
      btn.classList.toggle("selected", active);
      if (active) {
        try {
          btn.scrollIntoView({
            block: "nearest",
            behavior: window.CC_UI && window.CC_UI.reducedMotion() ? "auto" : "smooth",
          });
        } catch {}
      }
    });
  }

  // ---- SVG 6-mo Billing Sparkline ----
  function renderSparkline(rows) {
    const maxV = Math.max(1, ...rows.map((r) => r.value));
    const w = 320, h = 112, padL = 8, padR = 8, top = 18, bot = 24;
    const pw = w - padL - padR, ph = h - top - bot;
    const step = pw / Math.max(1, rows.length);
    const bw = step * 0.62;
    const bars = rows
      .map((r, i) => {
        const cx = padL + step * (i + 0.5);
        const bh = r.value > 0 ? Math.max(4, (r.value / maxV) * ph) : 2;
        const by = top + ph - bh;
        const color = r.value > 0 ? (i === rows.length - 1 ? "var(--primary)" : "var(--muted)") : "var(--hairline)";
        const mo = r.month.slice(5);
        return `
          <rect x="${(cx - bw / 2).toFixed(1)}" y="${by.toFixed(1)}" width="${bw.toFixed(1)}" height="${bh.toFixed(1)}" rx="4" fill="${color}" stroke="${i === rows.length - 1 && r.value > 0 ? "var(--border-strong)" : "none"}" stroke-width="0.75"/>
          <text x="${cx.toFixed(1)}" y="${(by - 4).toFixed(1)}" text-anchor="middle" font-size="9" font-weight="700" class="svg-axis-ink">${r.units > 0 ? r.units + "u" : "0"}</text>
          <text x="${cx.toFixed(1)}" y="${h - 6}" text-anchor="middle" font-size="10" class="svg-axis-muted">${mo}</text>
        `;
      })
      .join("");
    return `<svg viewBox="0 0 ${w} ${h}" width="100%" height="112" role="img" aria-label="6-month billing units chart">${bars}</svg>`;
  }

  // ---- S3: Outlet Brief ----
  async function openBrief(outletCode) {
    stopTimer();
    stopSearchDebounce();
    state.selectedOutletCode = outletCode;
    highlightSelectedCard();
    setView("brief");
    const seq = ++state.briefSeq;
    elDetail.innerHTML = skeletonHtml(3);
    setPrimaryCta("");
    try {
      const res = await fetch(`/api/outlets/${encodeURIComponent(outletCode)}/brief`);
      if (!res.ok) throw new Error("brief failed");
      const data = await res.json();
      if (seq !== state.briefSeq) return;
      state.asOfDate = data.as_of_date;
      state.brief = data;
      setLS(LS_BRIEF(outletCode), data);
      renderBrief(data, false);
    } catch {
      if (seq !== state.briefSeq) return;
      const cached = getLS(LS_BRIEF(outletCode));
      if (cached) {
        state.brief = cached;
        renderBrief(cached, true);
      } else {
        elDetail.innerHTML = `
          <div class="banner banner-red">
            <strong>Offline</strong> and no cached brief for ${esc(outletCode)}.
            <button id="btn-retry-brief" class="btn btn-secondary mt-8" type="button">Retry</button>
          </div>`;
        const rb = document.getElementById("btn-retry-brief");
        if (rb) rb.addEventListener("click", () => openBrief(outletCode));
      }
    }
  }

  function renderBriefMiniSpark(rows) {
    if (!rows || !rows.length) return "";
    const vals = rows.map((r) => Number(r.value || 0));
    const maxV = Math.max(1, ...vals);
    const W = 136, H = 36, pad = 3;
    const step = vals.length > 1 ? (W - pad * 2) / (vals.length - 1) : 0;
    const pts = vals
      .map((v, i) => `${(pad + i * step).toFixed(1)},${(H - pad - (v / maxV) * (H - pad * 2)).toFixed(1)}`)
      .join(" ");
    const lx = pad + (vals.length - 1) * step;
    const ly = H - pad - (vals[vals.length - 1] / maxV) * (H - pad * 2);
    return `<svg viewBox="0 0 ${W} ${H}" width="100%" height="36" role="img" aria-label="6-month revenue sparkline">
      <polyline fill="none" stroke="var(--kp-muted)" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" points="${pts}"/>
      <circle cx="${lx.toFixed(1)}" cy="${ly.toFixed(1)}" r="3.5" fill="var(--kp-accent)"/>
    </svg>`;
  }

  function kpBucketBadge(bucket) {
    const [bTxt] = bucketLabel(bucket);
    if (bucket === "steady_active") return [bTxt, "kp-badge-olive"];
    if (bucket === "sharp_drop" || bucket === "missed_last_month") return [bTxt, "kp-badge-brick"];
    if (bucket === "mild_drop" || bucket === "volatile_or_sliding" || bucket === "lapsed_2m_plus") return [bTxt, "kp-badge-ochre"];
    return [bTxt, "kp-badge-tint"];
  }

  function renderBrief(data, fromCache) {
    setView("brief");
    const o = data.outlet;
    setHeader(o.outlet_name, `${o.outlet_code} · ${o.type} · ${o.town}`, true);

    const rebound = isReboundOutlet(o);
    const [bTxt, bCls] = rebound ? ["Rebounded", "kp-badge-ochre"] : kpBucketBadge(o.score_bucket);
    const momTxt = rebound
      ? `${inrShort(o.val_prev_month)} → ${inrShort(o.val_last_month)} rebound`
      : o.mom_pct_change == null
        ? "No prior-month bill"
        : Math.abs(o.mom_pct_change * 100) < 0.5
          ? "Flat vs prev month"
          : `${o.mom_pct_change > 0 ? "+" : ""}${(o.mom_pct_change * 100).toFixed(0)}% vs prev month`;
    const reasonText = formatCounterReason(o, data.as_of_date);

    const phoneIcon = `<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M22 16.92v3a2 2 0 0 1-2.18 2 19.79 19.79 0 0 1-8.63-3.07 19.5 19.5 0 0 1-6-6A19.79 19.79 0 0 1 2.12 4.18 2 2 0 0 1 4.11 2h3a2 2 0 0 1 2 1.72c.12.9.33 1.77.62 2.61a2 2 0 0 1-.45 2.11L8.09 9.91a16 16 0 0 0 6 6l1.47-1.19a2 2 0 0 1 2.11-.45c.84.29 1.71.5 2.61.62A2 2 0 0 1 22 16.92z"/></svg>`;
    const phoneHtml = o.phone_clean
      ? `<a class="kp-btn-quiet" href="tel:${esc(o.phone_clean)}" aria-label="Call ${esc(o.phone_clean)}">${phoneIcon}<span>Call ${esc(o.phone_clean)}</span></a>`
      : `<span class="kp-badge kp-badge-tint">No valid phone</span>`;

    const lp = data.last_promise;
    const briefDraft = getLS(LS_DRAFT(state.bdmCode, o.outlet_code));
    const currentPromiseStatus = (briefDraft && briefDraft.last_promise_status) || "";
    const lpSec = lp
      ? `<div class="kp-sec" id="last-promise-card" role="region" aria-label="Last promise carried forward">
           <p class="kp-eyebrow"><span>Last promise · saved ${esc(lp.saved_date)}</span><span class="kp-badge kp-badge-ochre">Follow up</span></p>
           <p style="margin:6px 0 0;font-size:15px;color:var(--kp-ink);">${esc(lp.text)}</p>
           <div class="kp-seg" role="group" aria-label="Last promise status">
             ${["Done", "Partly", "Not yet", "N/A"]
               .map(
                 (st) =>
                   `<button type="button" class="kp-seg-btn ${currentPromiseStatus === st ? "active" : ""}" data-brief-promise="${esc(st)}">${esc(st)}</button>`
               )
               .join("")}
           </div>
         </div>`
      : "";

    const tt = data.talk_track;
    const activeTT = state.briefTalkTab || "say";
    const ttSec = tt
      ? `<div class="kp-sec kp-tt-sec" role="region" aria-label="Counter talk track">
           <p class="kp-eyebrow"><span>Talk track</span></p>
           <div class="kp-seg" role="tablist" aria-label="Talk track prompts">
             ${[["say", "Say"], ["ask", "Ask"], ["offer", "Offer"]]
               .map(
                 ([k, lbl]) =>
                   `<button type="button" role="tab" aria-selected="${activeTT === k ? "true" : "false"}" class="kp-seg-btn ${activeTT === k ? "active" : ""}" data-tt-tab="${k}">${lbl}</button>`
               )
               .join("")}
           </div>
           <p class="kp-seg-panel" id="kp-tt-text">${esc(tt[activeTT] || tt.say)}</p>
         </div>`
      : "";

    const pairSec = o.pair_display_note
      ? `<div class="kp-sec kp-sec-tint">
           <p style="margin:0;font-size:13px;line-height:1.45;"><strong>Shared listing:</strong> ${esc(o.pair_display_note)}. Both records remain separate — check-in confirms by outlet name.</p>
         </div>`
      : "";

    const mismatchSec = o.status_billing_mismatch
      ? `<div class="kp-sec kp-sec-muted">
           <p style="margin:0;font-size:13px;color:var(--kp-muted);">Master status says <em>${esc(o.status_clean)}</em>, which conflicts with actual billing. Rely on the 6-month trend above.</p>
         </div>`
      : "";

    const lv = data.last_visit;
    const lvSec = lv
      ? `<div class="kp-sec">
           <p class="kp-eyebrow"><span>Last remark · old log (not verified)</span><span>${esc(lv.visit_date)}</span></p>
           <p style="margin:6px 0 0;font-size:14px;color:var(--kp-ink);">${esc(lv.remarks)}</p>
           <p style="margin:4px 0 0;font-size:12px;color:var(--kp-muted);">${esc(lv.purpose)}${lv.is_closed_or_unavailable ? " · Marked closed/unavailable" : ""} · Duration: ${lv.duration_missing ? "not recorded" : esc(lv.duration_mins) + " min (unreliable)"}</p>
         </div>`
      : `<div class="kp-sec">
           <p class="kp-eyebrow"><span>Last remark · old log (not verified)</span></p>
           <p style="margin:6px 0 0;font-size:13px;color:var(--kp-muted);">No non-burst visit in the old log.</p>
         </div>`;

    const nm = data.neighbour_map;
    const nmCount = nm && nm.neighbours ? nm.neighbours.length : 0;
    const mapSummaryLabel =
      nm && !nm.has_coords
        ? "Nearby pins (50 m) — no coordinates on file"
        : `Nearby pins (${nm ? Number(nm.radius_m || 50) : 50} m) — ${nmCount} match${nmCount === 1 ? "" : "es"}`;
    const mapInner = nm
      ? nm.has_coords
        ? renderNeighbourMap(nm).replace(/^<div class="card">/, "").replace(/<\/div>$/, "")
        : `<p style="margin:4px 0 0;font-size:13px;color:var(--kp-muted);">No GPS coordinates stored for ${esc(o.outlet_code)}. Check-in will be marked unverifiable (or ambiguous if paired).</p>`
      : "";

    const sb = data.score_breakdown;
    const sbSec = sb
      ? `<div class="kp-sec">
           <details class="kp-details rank-details">
             <summary>Why this rank? (Score ${Number(o.priority_score).toFixed(1)})</summary>
             <div class="kp-details-body">
               <div class="kp-factor-line">
                 <div class="kp-factor-item"><strong>${Number(sb.value_at_stake).toFixed(3)}</strong>Value</div>
                 <div class="kp-factor-item"><strong>${Number(sb.lapse_risk).toFixed(3)}</strong>Lapse</div>
                 <div class="kp-factor-item"><strong>${Number(sb.neglect_factor).toFixed(3)}</strong>Neglect</div>
               </div>
               <p style="margin:8px 0 0;">100 × ${Number(sb.value_at_stake).toFixed(3)} × ${Number(sb.lapse_risk).toFixed(3)} × ${Number(sb.neglect_factor).toFixed(3)} = ${Number(sb.priority_score).toFixed(1)}</p>
             </div>
           </details>
         </div>`
      : "";

    const cacheSec = fromCache
      ? `<div class="kp-sec kp-sec-tint"><p style="margin:0;font-size:13px;"><strong>Offline:</strong> showing last saved brief.</p></div>`
      : "";

    elDetail.innerHTML = `
      <div class="kp-brief-wrap">
        <div class="kp-brief-grid">
          <div class="kp-brief-main">
            <article class="kp-sheet" aria-label="Outlet brief">
              ${cacheSec}
              ${pairSec}
              <div class="kp-sec">
                <p class="kp-eyebrow">
                  <span>${esc(data.as_of_date.slice(0, 7))} billing · 6-mo ${inrShort(o.total_value_6m)}</span>
                  <span class="kp-badge ${bCls}">${esc(bTxt)}</span>
                </p>
                <div class="kp-kpi-row">
                  <div>
                    <div class="kp-kpi-num">${inrShort(o.val_last_month)}</div>
                    <div class="kp-kpi-sub">${esc(momTxt)} · ${o.visits_nonburst_90d} visit(s) in 90d</div>
                  </div>
                  <div class="kp-spark-box">${renderBriefMiniSpark(data.billing_6m)}</div>
                </div>
                <p class="kp-say-first"><span class="kp-say-label">Say this first</span>${esc(reasonText)}</p>
              </div>
              ${lpSec}
              ${ttSec}
              <div class="kp-sec">
                <div class="kp-owner-row">
                  <div>
                    <p class="kp-eyebrow">Owner (display only)</p>
                    <p class="kp-owner-name">${esc(o.owner_name)}</p>
                  </div>
                  ${phoneHtml}
                </div>
              </div>
            </article>
            <div class="detail-inline-cta"></div>
          </div>
          <aside class="kp-brief-side" aria-label="Outlet details and nearby pins">
            <article class="kp-sheet">
              <div class="kp-sec">
                <details class="kp-details">
                  <summary>Details (credit, last remark, rank)</summary>
                  <div class="kp-details-body" style="padding-top:10px;">
                    <p style="margin:0 0 8px;color:var(--kp-ink);"><strong>Credit terms:</strong> ${esc(o.credit_label)}<br><span style="font-size:12px;color:var(--kp-muted);">No receivables ledger available — never guess an amount owed.</span></p>
                    ${
                      o.status_billing_mismatch
                        ? `<p style="margin:0 0 8px;color:var(--kp-ochre);"><strong>Status note:</strong> Master says <em>${esc(o.status_clean)}</em>, which conflicts with actual billing.</p>`
                        : ""
                    }
                    ${
                      lv
                        ? `<p style="margin:0 0 8px;color:var(--kp-ink);"><strong>Last remark (old log, not verified · ${esc(lv.visit_date)}):</strong> ${esc(lv.remarks)}<br><span style="font-size:12px;color:var(--kp-muted);">${esc(lv.purpose)} · Duration: ${lv.duration_missing ? "not recorded" : esc(lv.duration_mins) + " min (unreliable)"}</span></p>`
                        : `<p style="margin:0 0 8px;color:var(--kp-muted);">No non-burst visit in the old log (not verified).</p>`
                    }
                    ${
                      sb
                        ? `<p style="margin:8px 0 4px;color:var(--kp-ink);"><strong>Rank breakdown (Score ${Number(o.priority_score).toFixed(1)}):</strong></p>
                           <div class="kp-factor-line">
                             <div class="kp-factor-item"><strong>${Number(sb.value_at_stake).toFixed(3)}</strong>Value</div>
                             <div class="kp-factor-item"><strong>${Number(sb.lapse_risk).toFixed(3)}</strong>Lapse</div>
                             <div class="kp-factor-item"><strong>${Number(sb.neglect_factor).toFixed(3)}</strong>Neglect</div>
                           </div>
                           <p style="margin:6px 0 0;font-size:12px;">100 × ${Number(sb.value_at_stake).toFixed(3)} × ${Number(sb.lapse_risk).toFixed(3)} × ${Number(sb.neglect_factor).toFixed(3)} = ${Number(sb.priority_score).toFixed(1)}</p>`
                        : ""
                    }
                  </div>
                </details>
              </div>
              <div class="kp-sec">
                <details class="kp-details">
                  <summary>${esc(mapSummaryLabel)}</summary>
                  <div class="kp-details-body">${mapInner}</div>
                </details>
              </div>
            </article>
          </aside>
        </div>
      </div>
    `;

    elDetail.querySelectorAll("[data-tt-tab]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const k = btn.getAttribute("data-tt-tab");
        state.briefTalkTab = k;
        elDetail.querySelectorAll("[data-tt-tab]").forEach((b) => {
          const on = b.getAttribute("data-tt-tab") === k;
          b.classList.toggle("active", on);
          b.setAttribute("aria-selected", on ? "true" : "false");
        });
        const panel = elDetail.querySelector("#kp-tt-text");
        if (panel && tt) panel.textContent = tt[k] || tt.say;
      });
    });

    const existingDraft = getLS(LS_DRAFT(state.bdmCode, o.outlet_code));
    elDetail.querySelectorAll("[data-brief-promise]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const st = btn.getAttribute("data-brief-promise");
        const dkey = LS_DRAFT(state.bdmCode, o.outlet_code);
        const d = getLS(dkey) || {
          client_visit_id: uuid(),
          bdm_code: state.bdmCode,
          outlet_code: o.outlet_code,
          started_at: new Date().toISOString(),
          outcome_status: "completed",
          user_lat: null,
          user_lng: null,
          gps_accuracy_m: null,
          gps_error: null,
          gps_state: "idle",
          confirmed_outlet_ref: "",
          checklist: {},
          collected_amount_rs: "",
          next_order_units: "",
          next_order_tier: "",
          last_promise_text: lp ? lp.text : "",
          last_promise_status: "",
        };
        d.last_promise_text = lp ? lp.text : "";
        d.last_promise_status = st;
        setLS(dkey, d);
        renderBrief(data, fromCache);
      });
    });

    const btnLabel = existingDraft ? "Resume Check-In (Draft Saved)" : "Start Check-In";

    setPrimaryCta(
      `<button id="btn-start-visit" class="kp-btn-primary" type="button">${btnLabel}</button>`,
      (root) => {
        const b = root.querySelector("#btn-start-visit");
        if (b) b.addEventListener("click", () => openVisit(data));
      }
    );
  }

  // ---- S4: Check-In + 5-item Checklist ----
  function openVisit(brief) {
    setView("visit");
    const o = brief.outlet;
    const key = LS_DRAFT(state.bdmCode, o.outlet_code);
    let draft = getLS(key);
    if (!draft) {
      draft = {
        client_visit_id: uuid(),
        bdm_code: state.bdmCode,
        outlet_code: o.outlet_code,
        started_at: new Date().toISOString(),
        outcome_status: "completed",
        user_lat: null,
        user_lng: null,
        gps_accuracy_m: null,
        gps_error: null,
        gps_state: "idle",
        confirmed_outlet_ref: "",
        checklist: {},
        collected_amount_rs: "",
        next_order_units: "",
        next_order_tier: "",
        last_promise_text: brief.last_promise ? brief.last_promise.text : "",
        last_promise_status: "",
      };
      setLS(key, draft);
    } else if (brief.last_promise && !draft.last_promise_text) {
      draft.last_promise_text = brief.last_promise.text;
    }
    state.draft = draft;
    renderVisit(brief, draft);
    if (draft.gps_state === "idle" && o.coords_flag === "valid") {
      captureGps(false);
    }
  }

  function saveDraft() {
    if (state.draft) {
      setLS(LS_DRAFT(state.bdmCode, state.draft.outlet_code), state.draft);
      const ind = elDetail.querySelector("#draft-status");
      if (ind) {
        const now = new Date();
        const hh = String(now.getHours()).padStart(2, "0");
        const mm = String(now.getMinutes()).padStart(2, "0");
        ind.textContent = `Draft saved ${hh}:${mm}`;
        ind.classList.remove("hidden");
      }
    }
  }

  function haversineM(lat1, lon1, lat2, lon2) {
    const R = 6371000;
    const p1 = (lat1 * Math.PI) / 180;
    const p2 = (lat2 * Math.PI) / 180;
    const dp = ((lat2 - lat1) * Math.PI) / 180;
    const dl = ((lon2 - lon1) * Math.PI) / 180;
    const a = Math.sin(dp / 2) ** 2 + Math.cos(p1) * Math.cos(p2) * Math.sin(dl / 2) ** 2;
    return 2 * R * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a));
  }

  function computeLocalCheckinPreview(brief, draft) {
    const o = brief.outlet;
    const gc = brief.gps_constants || { verified_radius_m: 150, max_radius_m: 250, max_accuracy_m: 100 };
    if (o.is_ambiguous_listing) {
      return {
        cls: "banner-amber",
        badge: "Location ambiguous",
        msg:
          o.duplicate_pair_rule === "name_phone_match_no_coords"
            ? "Possible duplicate listing (same name & phone, no GPS). Confirm the outlet name below (saved as BDM-declared)."
            : "Shares pin or sits within 50 m of another listing. Confirm the outlet name below (saved as BDM-declared).",
      };
    }
    if (o.coords_flag !== "valid") {
      return {
        cls: "banner-slate",
        badge: "Unverifiable",
        msg: "No GPS coordinates on file for this outlet. Visit will still save honestly.",
      };
    }
    if (draft.gps_state === "fetching") {
      return { cls: "banner-slate", badge: "Checking GPS…", msg: "Waiting for browser location…" };
    }
    if (draft.user_lat == null || draft.user_lng == null) {
      return {
        cls: "banner-red",
        badge: "Unverifiable",
        msg: draft.gps_error || "GPS denied or unavailable. Visit will still save as unverifiable.",
      };
    }
    const d = Math.round(haversineM(draft.user_lat, draft.user_lng, o.latitude, o.longitude));
    const acc = draft.gps_accuracy_m != null ? Math.round(draft.gps_accuracy_m) : null;
    if (acc != null && acc > gc.max_accuracy_m) {
      return {
        cls: "banner-amber",
        badge: "Unverifiable (low accuracy)",
        msg: `Distance ~${d} m, but GPS accuracy (±${acc} m) exceeds ${gc.max_accuracy_m} m limit.`,
      };
    }
    if (d <= gc.verified_radius_m) {
      return {
        cls: "banner-green",
        badge: "Verified",
        msg: `${d} m from outlet pin${acc != null ? ` (±${acc} m)` : ""}.`,
      };
    }
    return {
      cls: "banner-amber",
      badge: "Unverifiable",
      msg: `${d} m from outlet pin (verified <= ${gc.verified_radius_m} m, max ${gc.max_radius_m} m).`,
    };
  }

  function captureGps(forceFresh = false) {
    if (!navigator.geolocation) {
      state.draft.gps_state = "error";
      state.draft.gps_error = "Geolocation not supported on this device.";
      saveDraft();
      renderVisit(state.brief, state.draft);
      return;
    }
    state.draft.gps_state = "fetching";
    saveDraft();
    renderVisit(state.brief, state.draft);
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        state.draft.gps_state = "ok";
        state.draft.user_lat = pos.coords.latitude;
        state.draft.user_lng = pos.coords.longitude;
        state.draft.gps_accuracy_m = pos.coords.accuracy;
        state.draft.gps_error = null;
        saveDraft();
        if (state.view === "visit") renderVisit(state.brief, state.draft);
      },
      (err) => {
        state.draft.gps_state = "error";
        state.draft.gps_error =
          err.code === 1
            ? "GPS permission denied."
            : err.code === 3
              ? "GPS timed out."
              : "GPS unavailable.";
        saveDraft();
        if (state.view === "visit") renderVisit(state.brief, state.draft);
      },
      { enableHighAccuracy: true, timeout: 8000, maximumAge: forceFresh ? 0 : 15000 }
    );
  }

  function renderVisit(brief, draft) {
    stopTimer();
    setView("visit");
    const o = brief.outlet;
    setHeader(o.outlet_name, `${o.outlet_code} · Timer running`, true);

    const preview = computeLocalCheckinPreview(brief, draft);
    const confirmHtml = o.is_ambiguous_listing
      ? `<div class="mt-8">
           <p class="section-label" style="font-size:14px;">Tap the exact outlet you are standing in (saved as BDM-declared):</p>
           ${brief.confirm_choices
             .map((c) => {
               const active = draft.confirmed_outlet_ref === c.ref;
               return `<button type="button" class="confirm-btn ${active ? "active" : ""}" data-confirm="${esc(c.ref)}">${esc(c.outlet_name)} <span class="muted">(${esc(c.outlet_code)})</span></button>`;
             })
             .join("")}
         </div>`
      : "";

    const gpsRetryBtn =
      o.coords_flag === "valid"
        ? `<button type="button" id="btn-retry-gps" class="btn btn-secondary mt-8" style="min-height:48px;font-size:14px;">Refresh GPS reading</button>`
        : "";

    const isQuickExit = draft.outcome_status !== "completed";

    const checklistHtml = isQuickExit
      ? `<div class="card">
           <p class="section-label">Quick attempt note (optional)</p>
           <p class="hint">This counts as an attempt. The shop stays in today's beat marked <strong>Revisit</strong>.</p>
           <input id="quick-note" class="text-input" type="text" aria-label="Quick attempt note" placeholder="e.g. Owner back at 5 pm" value="${esc(draft.checklist.quick_note || "")}">
         </div>`
      : brief.checklist.map((item) => renderChecklistItem(item, draft)).join("");

    const locIcon =
      preview.badge === "Verified"
        ? `<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M22 11.08V12a10 10 0 1 1-5.93-9.14"/><polyline points="22 4 12 14.01 9 11.01"/></svg>`
        : preview.badge === "Location ambiguous"
          ? `<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"/><line x1="12" y1="9" x2="12" y2="13"/><line x1="12" y1="17" x2="12.01" y2="17"/></svg>`
          : `<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="10"/><path d="M9.09 9a3 3 0 0 1 5.83 1c0 2-3 3-3 3"/><line x1="12" y1="17" x2="12.01" y2="17"/></svg>`;

    const stepLocCls = o.is_ambiguous_listing ? (draft.confirmed_outlet_ref ? "done" : "active") : preview.badge === "Verified" ? "done" : "active";
    const stepConvCls = stepLocCls === "done" ? "active" : "";

    elDetail.innerHTML = `
      <div class="kp-flow-steps" aria-label="Check-in steps">
        <div class="kp-flow-pill ${stepLocCls}">1. Location</div>
        <div class="kp-flow-pill ${stepConvCls}">2. Conversation</div>
        <div class="kp-flow-pill">3. Save</div>
      </div>

      <div class="banner ${preview.cls}">
        <div class="kp-loc-head">
          <span class="kp-loc-title">${locIcon}Check-in: ${esc(preview.badge)}</span>
          <span style="display:flex;gap:6px;align-items:center;">
            <span id="draft-status" class="draft-indicator" role="status">Draft saved</span>
            <span id="live-timer" class="pill pill-slate tabular">00:00</span>
          </span>
        </div>
        <div class="mt-8" style="font-size:13px;">${esc(preview.msg)}</div>
        ${confirmHtml}
        ${gpsRetryBtn}
      </div>

      <div class="card">
        <p class="section-label">Counter outcome</p>
        <div class="chips">
          <button type="button" class="chip ${draft.outcome_status === "completed" ? "active" : ""}" data-outcome="completed">Owner met</button>
          <button type="button" class="chip ${draft.outcome_status === "shop_closed" ? "active" : ""}" data-outcome="shop_closed">Shop closed</button>
          <button type="button" class="chip ${draft.outcome_status === "owner_unavailable" ? "active" : ""}" data-outcome="owner_unavailable">Owner not available</button>
        </div>
      </div>

      ${checklistHtml}
      <div class="detail-inline-cta"></div>
    `;

    const timerEl = elDetail.querySelector("#live-timer");
    const tick = () => {
      const elapsed = (Date.now() - new Date(draft.started_at).getTime()) / 1000;
      if (timerEl) timerEl.textContent = formatMMSS(elapsed);
    };
    tick();
    state.timerHandle = setInterval(tick, 1000);

    const retryBtn = elDetail.querySelector("#btn-retry-gps");
    if (retryBtn) retryBtn.addEventListener("click", () => captureGps(true));

    elDetail.querySelectorAll("[data-confirm]").forEach((b) => {
      b.addEventListener("click", () => {
        draft.confirmed_outlet_ref = b.getAttribute("data-confirm");
        saveDraft();
        renderVisit(brief, draft);
      });
    });

    elDetail.querySelectorAll("[data-outcome]").forEach((b) => {
      b.addEventListener("click", () => {
        draft.outcome_status = b.getAttribute("data-outcome");
        saveDraft();
        renderVisit(brief, draft);
      });
    });

    const quickNote = elDetail.querySelector("#quick-note");
    if (quickNote) {
      quickNote.addEventListener("input", () => {
        draft.checklist.quick_note = quickNote.value;
        saveDraft();
      });
    }

    elDetail.querySelectorAll("[data-chip-item]").forEach((b) => {
      b.addEventListener("click", () => {
        const id = b.getAttribute("data-chip-item");
        const val = b.getAttribute("data-val");
        if (!draft.checklist[id] || typeof draft.checklist[id] !== "object") {
          draft.checklist[id] = { choice: "", note: "" };
        }
        draft.checklist[id].choice = val;
        saveDraft();
        renderVisit(brief, draft);
      });
    });

    elDetail.querySelectorAll("[data-note-item]").forEach((inp) => {
      inp.addEventListener("input", () => {
        const id = inp.getAttribute("data-note-item");
        if (!draft.checklist[id] || typeof draft.checklist[id] !== "object") {
          draft.checklist[id] = { choice: "", note: "" };
        }
        draft.checklist[id].note = inp.value;
        saveDraft();
      });
    });

    const colInp = elDetail.querySelector("#inp-collected");
    if (colInp) {
      colInp.addEventListener("input", () => {
        draft.collected_amount_rs = colInp.value;
        saveDraft();
      });
    }

    const unitsInp = elDetail.querySelector("#inp-order-units");
    if (unitsInp) {
      unitsInp.addEventListener("input", () => {
        draft.next_order_units = unitsInp.value;
        saveDraft();
      });
    }

    elDetail.querySelectorAll("[data-quick-unit]").forEach((b) => {
      b.addEventListener("click", () => {
        draft.next_order_units = b.getAttribute("data-quick-unit");
        saveDraft();
        renderVisit(brief, draft);
      });
    });

    elDetail.querySelectorAll("[data-tier]").forEach((b) => {
      b.addEventListener("click", () => {
        draft.next_order_tier = b.getAttribute("data-tier");
        saveDraft();
        renderVisit(brief, draft);
      });
    });

    elDetail.querySelectorAll("[data-promise-status]").forEach((b) => {
      b.addEventListener("click", () => {
        draft.last_promise_status = b.getAttribute("data-promise-status");
        draft.last_promise_text = brief.last_promise ? brief.last_promise.text : "";
        saveDraft();
        renderVisit(brief, draft);
      });
    });

    setPrimaryCta(
      `<button id="btn-save-visit" class="kp-btn-primary" type="button">Save Visit</button>`,
      (root) => {
        const b = root.querySelector("#btn-save-visit");
        if (b) b.addEventListener("click", submitVisit);
      }
    );
  }

  function renderChecklistItem(item, draft) {
    const valObj = draft.checklist[item.id] || {};
    if (item.kind === "chips" || item.kind === "chips_note") {
      const chips = item.options
        .map(
          (opt) =>
            `<button type="button" class="chip ${valObj.choice === opt ? "active" : ""}" data-chip-item="${esc(item.id)}" data-val="${esc(opt)}">${esc(opt)}</button>`
        )
        .join("");
      const note =
        item.kind === "chips_note"
          ? `<input class="text-input mt-8" type="text" aria-label="${esc(item.label)} note" data-note-item="${esc(item.id)}" placeholder="${esc(item.note_placeholder || "Note")}" value="${esc(valObj.note || "")}">`
          : "";
      const lpBlock =
        item.id === "help_committed" && state.brief && state.brief.last_promise
          ? `<div class="promise-inline" role="group" aria-label="Last promise follow-up">
               <p class="hint" style="margin:0 0 6px;"><strong>Last promise (${esc(state.brief.last_promise.saved_date)}):</strong> ${esc(state.brief.last_promise.text)}</p>
               <div class="chips">
                 ${["Done", "Partly", "Not yet", "N/A"]
                   .map(
                     (st) =>
                       `<button type="button" class="chip ${draft.last_promise_status === st ? "active" : ""}" data-promise-status="${esc(st)}">${esc(st)}</button>`
                   )
                   .join("")}
               </div>
             </div>`
          : "";
      return `<div class="card">${lpBlock}<p class="section-label">${esc(item.label)}</p><div class="chips">${chips}</div>${note}</div>`;
    }
    if (item.kind === "number") {
      return `
        <div class="card">
          <p class="section-label">${esc(item.label)}</p>
          <p class="hint">${esc(item.hint || "")}</p>
          <input id="inp-collected" class="num-input" type="number" min="0" inputmode="numeric" aria-label="Payment collected today in rupees" placeholder="${esc(item.placeholder || "0")}" value="${esc(draft.collected_amount_rs)}">
        </div>`;
    }
    if (item.kind === "order_units") {
      const quick = item.quick_units
        .map(
          (u) =>
            `<button type="button" class="chip ${String(draft.next_order_units) === String(u) ? "active" : ""}" data-quick-unit="${u}">${u} units</button>`
        )
        .join("");
      const tiers = item.tiers
        .map(
          (t) =>
            `<button type="button" class="chip ${draft.next_order_tier === t ? "active" : ""}" data-tier="${esc(t)}">${esc(t)}</button>`
        )
        .join("");
      return `
        <div class="card">
          <p class="section-label">${esc(item.label)}</p>
          <div class="chips">${quick}</div>
          <input id="inp-order-units" class="num-input mt-8" type="number" min="0" inputmode="numeric" aria-label="Next order units" placeholder="Or type units" value="${esc(draft.next_order_units)}">
          <div class="chips mt-8">${tiers}</div>
        </div>`;
    }
    return "";
  }

  async function submitVisit() {
    const brief = state.brief;
    const draft = state.draft;
    const o = brief.outlet;

    if (o.is_ambiguous_listing && !draft.confirmed_outlet_ref) {
      alert("Please tap one of the outlet name buttons at the top to confirm which listing you visited (saved as BDM-declared).");
      elDetail.scrollTop = 0;
      window.scrollTo({ top: 0, behavior: "smooth" });
      return;
    }

    const savedAt = new Date().toISOString();
    const collected =
      draft.outcome_status === "completed" && draft.collected_amount_rs !== ""
        ? Math.max(0, parseInt(draft.collected_amount_rs, 10) || 0)
        : null;
    const nextUnits =
      draft.outcome_status === "completed" && draft.next_order_units !== ""
        ? Math.max(0, parseInt(draft.next_order_units, 10) || 0)
        : null;

    const checklistPayload = {};
    if (draft.outcome_status === "completed") {
      brief.checklist.forEach((it) => {
        if (it.id === "collected_amount_rs") checklistPayload[it.id] = collected;
        else if (it.id === "next_order_units") checklistPayload[it.id] = { units: nextUnits, tier: draft.next_order_tier || "" };
        else checklistPayload[it.id] = draft.checklist[it.id] || null;
      });
    } else if (draft.checklist.quick_note) {
      checklistPayload.quick_note = draft.checklist.quick_note;
    }

    const payload = {
      client_visit_id: draft.client_visit_id,
      bdm_code: draft.bdm_code,
      outlet_code: draft.outlet_code,
      started_at: draft.started_at,
      saved_at: savedAt,
      outcome_status: draft.outcome_status,
      user_lat: draft.user_lat,
      user_lng: draft.user_lng,
      gps_accuracy_m: draft.gps_accuracy_m,
      gps_error: draft.gps_error,
      confirmed_outlet_ref: draft.confirmed_outlet_ref || "",
      checklist: checklistPayload,
      collected_amount_rs: collected,
      next_order_units: nextUnits,
      next_order_tier: draft.next_order_tier || "",
      last_promise_text: draft.last_promise_text || (brief.last_promise ? brief.last_promise.text : ""),
      last_promise_status: draft.last_promise_status || "",
      saved_offline: false,
    };

    document.querySelectorAll("#btn-save-visit").forEach((b) => {
      b.disabled = true;
      b.textContent = "Saving…";
    });

    try {
      const res = await fetch("/api/visits", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({ detail: "Server error" }));
        alert(err.detail || "Could not save visit");
        document.querySelectorAll("#btn-save-visit").forEach((b) => {
          b.disabled = false;
          b.textContent = "Save Visit";
        });
        return;
      }
      const data = await res.json();
      delLS(LS_DRAFT(state.bdmCode, o.outlet_code));
      stopTimer();
      showToast(`Visit saved: ${o.outlet_code}`);
      vibrateShort();
      renderSaved(data.visit, false, o, data.nearby_next || null, payload.checklist);
      if (isWide() && state.bdmCode) loadBeat(state.bdmCode, state.includeAll, state.searchQuery, true);
    } catch {
      payload.saved_offline = true;
      const q = getOutbox();
      if (!q.some((x) => x.client_visit_id === payload.client_visit_id)) {
        q.push(payload);
        setOutbox(q);
      }
      delLS(LS_DRAFT(state.bdmCode, o.outlet_code));
      stopTimer();
      showToast(`Saved offline: ${o.outlet_code}`);
      vibrateShort();
      const durSec = Math.max(0, Math.round((new Date(savedAt) - new Date(draft.started_at)) / 1000));
      const preview = computeLocalCheckinPreview(brief, draft);
      const offlineStatus =
        preview.badge === "Verified"
          ? "verified (pending sync)"
          : preview.badge === "Location ambiguous"
            ? "location_ambiguous"
            : "unverifiable (pending sync)";
      renderSaved(
        {
          client_visit_id: payload.client_visit_id,
          duration_seconds: durSec,
          outcome_status: payload.outcome_status,
          checkin_status: offlineStatus,
          confirmed_outlet_ref: payload.confirmed_outlet_ref,
          confirmation_source: payload.confirmed_outlet_ref ? "BDM-declared" : "",
        },
        true,
        o,
        null,
        payload.checklist
      );
      if (isWide() && state.bdmCode) loadBeat(state.bdmCode, state.includeAll, state.searchQuery, true);
    }
  }

  function buildWhatsAppRecapUrl(outlet, visit, checklistPayload) {
    const phone = String(outlet.phone_clean || "").replace(/\D/g, "");
    if (!/^\d{10}$/.test(phone)) return null;
    const hc = checklistPayload && checklistPayload.help_committed;
    let helpTxt = "Follow-up confirmed";
    if (hc && typeof hc === "object") {
      const ch = String(hc.choice || "").trim();
      const nt = String(hc.note || "").trim();
      helpTxt = ch && nt ? `${ch} — ${nt}` : ch || nt || helpTxt;
    }
    const collected = visit.collected_amount_rs != null ? `Rs ${Number(visit.collected_amount_rs).toLocaleString("en-IN")}` : "Rs 0";
    const units = visit.next_order_units != null ? `${visit.next_order_units} unit(s)` : "TBD";
    const msg = `Hi ${outlet.outlet_name}, thanks for your time today!\n• Help agreed: ${helpTxt}\n• Collected today: ${collected}\n• Next order: ${units}\n— Sent from Counter Conversation`;
    return `https://wa.me/91${phone}?text=${encodeURIComponent(msg)}`;
  }

  // ---- S5: Saved & Next Stop ----
  function renderSaved(visit, offlineQueued, outlet, nearbyNext = null, checklistPayload = null) {
    setView("saved");
    setHeader("Visit Saved", `${outlet.outlet_name} (${outlet.outlet_code})`, true);

    const outcomePill =
      visit.outcome_status === "completed"
        ? `<span class="pill pill-green">Owner met · Done</span>`
        : `<span class="pill pill-amber">${esc(visit.outcome_status.replace("_", " "))} · Revisit</span>`;

    const syncHtml = offlineQueued
      ? `<div class="banner banner-amber"><strong>Saved offline.</strong> Queued safely on this phone and will sync automatically when network returns.</div>`
      : `<div class="banner banner-green"><strong>Saved to server.</strong> Duration computed automatically from start to save.</div>`;

    const refBanner = visit.confirmed_outlet_ref
      ? `<div class="banner banner-amber"><strong>Saved under record:</strong> <code>${esc(outlet.outlet_code)}</code><br><strong>Confirmed at counter:</strong> ${esc(visit.confirmed_outlet_ref)} (<em>${esc(visit.confirmation_source || "BDM-declared")}</em>)</div>`
      : "";

    const waUrl = buildWhatsAppRecapUrl(outlet, visit, checklistPayload);
    const waHtml = waUrl
      ? `<a id="btn-whatsapp-recap" class="kp-btn-quiet" style="width:100%;" href="${esc(waUrl)}" target="_blank" rel="noopener noreferrer">Send WhatsApp recap (${esc(outlet.phone_clean)})</a>
         <p class="muted" style="margin:4px 0 0;font-size:12px;">Opens WhatsApp on your phone — no message is sent by KadaiPulse.</p>`
      : `<p class="muted" style="margin:0;font-size:12px;">No valid 10-digit phone on file — WhatsApp recap unavailable.</p>`;

    const nearbyHtml = nearbyNext
      ? nearbyNext.has_coords
        ? `<div class="kp-sheet mt-12" id="nearby-next-card" role="region" aria-label="Nearby next outlets">
             <div class="kp-sec" style="padding:12px 16px;">
               <p class="kp-eyebrow"><span>Nearby next · within ${Math.round(Number(nearbyNext.radius_m || 1500))} m (stored coords)</span></p>
               ${
                 nearbyNext.outlets.length
                   ? nearbyNext.outlets
                       .map(
                         (n) => `<button type="button" class="kp-fu-row" style="padding:10px 0;border-bottom:1px solid var(--kp-hairline);" data-nearby-outlet="${esc(n.outlet_code)}">
                           <span><strong>#${n.rank_in_bdm} ${esc(n.outlet_name)}</strong> (${esc(n.outlet_code)})<br><span class="muted">${Math.round(n.distance_m)} m away · Score ${Number(n.priority_score).toFixed(1)}</span></span>
                           <span class="kp-badge kp-badge-tint">Open</span>
                         </button>`
                       )
                       .join("")
                   : `<p class="muted" style="margin:6px 0 0;">${esc(nearbyNext.note)}</p>`
               }
             </div>
           </div>`
        : `<div class="kp-sheet mt-12" id="nearby-next-card"><div class="kp-sec" style="padding:12px 16px;"><p class="kp-eyebrow">Nearby next</p><p class="muted" style="margin:4px 0 0;">${esc(nearbyNext.note)}</p></div></div>`
      : "";

    const nextStop = findNextOutlet(outlet.outlet_code);
    const nextBtn = nextStop
      ? `<button id="btn-next-stop" class="kp-btn-primary" type="button">Next stop: #${nextStop.rank_in_bdm} ${esc(nextStop.outlet_name)}</button>`
      : `<button id="btn-back-beat" class="kp-btn-primary" type="button">Back to Today's Beat</button>`;

    const durMmSs = formatMMSS(visit.duration_seconds);

    elDetail.innerHTML = `
      <div class="kp-brief-wrap">
        <div class="kp-flow-steps" aria-label="Check-in steps">
          <div class="kp-flow-pill done">1. Location</div>
          <div class="kp-flow-pill done">2. Conversation</div>
          <div class="kp-flow-pill active">3. Save</div>
        </div>
        <article class="kp-receipt" aria-label="Visit receipt">
          <div class="kp-receipt-head ${offlineQueued ? "offline" : ""}">
            <p class="kp-receipt-title">${offlineQueued ? "Queued on this device" : "Visit saved"}</p>
            <p class="kp-receipt-sub">${offlineQueued ? "Will sync automatically when back online." : "Duration computed automatically from start to save."}</p>
          </div>
          <div class="kp-receipt-row"><span>Outlet</span><strong>${esc(outlet.outlet_name)} (${esc(outlet.outlet_code)})</strong></div>
          <div class="kp-receipt-row"><span>Outcome</span><strong>${esc(visit.outcome_status === "completed" ? "Owner met · Done" : visit.outcome_status.replace("_", " ") + " · Revisit")}</strong></div>
          <div class="kp-receipt-row"><span>Check-in status</span><strong>${esc(visit.checkin_status)}</strong></div>
          ${visit.confirmed_outlet_ref ? `<div class="kp-receipt-row"><span>Confirmed at counter</span><strong>${esc(visit.confirmed_outlet_ref)} (${esc(visit.confirmation_source || "BDM-declared")})</strong></div>` : ""}
          <div class="kp-receipt-row"><span>Duration (mm:ss)</span><strong class="tabular">${durMmSs}</strong></div>
          <div class="kp-receipt-row"><span>Receipt ID</span><strong class="tabular">${esc(visit.client_visit_id.slice(0, 12))}</strong></div>
        </article>
        ${waHtml}
        ${nearbyHtml}
        ${nextStop ? `<div class="mt-12"><button id="btn-back-beat-2" class="kp-btn-quiet" style="width:100%;" type="button">Back to Today's Beat</button></div>` : ""}
        <div class="detail-inline-cta"></div>
      </div>
    `;

    elDetail.querySelectorAll("[data-nearby-outlet]").forEach((btn) => {
      btn.addEventListener("click", () => openBrief(btn.getAttribute("data-nearby-outlet")));
    });

    setPrimaryCta(nextBtn, (root) => {
      const nb = root.querySelector("#btn-next-stop");
      if (nb && nextStop) nb.addEventListener("click", () => openBrief(nextStop.outlet_code));
      const bb = root.querySelector("#btn-back-beat");
      if (bb) bb.addEventListener("click", () => loadBeat(state.bdmCode, state.includeAll, "", false));
    });
    const bb2 = elDetail.querySelector("#btn-back-beat-2");
    if (bb2) bb2.addEventListener("click", () => loadBeat(state.bdmCode, state.includeAll, "", false));
  }

  function findNextOutlet(currentCode) {
    const list = (state.beatData && state.beatData.outlets) || [];
    const idx = list.findIndex((x) => x.outlet_code === currentCode);
    if (idx >= 0 && idx + 1 < list.length) return list[idx + 1];
    return list.find((x) => x.outlet_code !== currentCode && x.today_status !== "Done") || null;
  }

  function updateStreamUi(connected, label) {
    state.sseConnected = connected;
    state.sseLabel = label;
    const el = document.getElementById("beat-stream-status");
    if (el) {
      el.className = `tally-stream-note ${connected ? "ok" : "warn"}`;
      el.textContent = label;
    }
    if (connected) {
      if (state.pollTimer) {
        clearInterval(state.pollTimer);
        state.pollTimer = null;
      }
    } else if (!state.pollTimer) {
      state.pollTimer = setInterval(() => {
        if (state.bdmCode && state.view !== "bdms" && navigator.onLine) {
          loadBeat(state.bdmCode, state.includeAll, state.searchQuery, true);
        }
      }, 5000);
    }
  }

  function connectTallyStream() {
    if (!window.EventSource) {
      updateStreamUi(false, "Refreshing every 5s (auto-backup)");
      return;
    }
    try {
      const es = new EventSource("/api/events");
      state.sse = es;
      es.addEventListener("connected", () => updateStreamUi(true, "Live updates on"));
      es.addEventListener("visit_saved", (ev) => {
        try {
          const data = JSON.parse(ev.data || "{}");
          if (data.demo) return; // DEMO replay events never affect BDM tally
          if (state.bdmCode && data.bdm_code === state.bdmCode) {
            loadBeat(state.bdmCode, state.includeAll, state.searchQuery, true);
          }
        } catch {
          if (state.bdmCode) loadBeat(state.bdmCode, state.includeAll, state.searchQuery, true);
        }
      });
      es.onerror = () => updateStreamUi(false, "Reconnecting — refreshing every 5s");
      window.addEventListener("beforeunload", () => {
        try {
          if (state.sse) state.sse.close();
        } catch {}
      });
    } catch {
      updateStreamUi(false, "Stream dropped — polling every 5s");
    }
  }

  // Boot
  renderSyncBanner();
  const deepOutlet = new URLSearchParams(window.location.search).get("outlet");
  if (deepOutlet && /^OA\d{4}$/i.test(deepOutlet.trim())) {
    const code = deepOutlet.trim().toUpperCase();
    fetch(`/api/outlets/${encodeURIComponent(code)}/brief`)
      .then((r) => (r.ok ? r.json() : null))
      .then((b) => {
        if (b && b.outlet) {
          state.bdmCode = b.outlet.assigned_bdm_code;
          loadBeat(b.outlet.assigned_bdm_code, false, code, true);
          openBrief(code);
        } else {
          loadBdms();
        }
      })
      .catch(loadBdms);
  } else {
    loadBdms();
  }
  connectTallyStream();
  if (navigator.onLine) flushOutbox();
})();
