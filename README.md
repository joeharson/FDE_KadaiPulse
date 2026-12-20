# The Counter Conversation

A responsive mobile-first web app (**v1.4 — KadaiPulse**) for Tamil Nadu iPhone field sales reps (BDMs). Before a rep steps up to a shop counter, it tells them **which 7 shops matter today, why, what follow-ups are due, and what to say** — then captures a quick, honest check-in, offers a local WhatsApp recap & nearby next stops, streams live updates to a read-only Live Board, and powers a read-only inline SVG Insights console.

**Live demo:** https://fde-kadaipulse.onrender.com/ *(Render free tier — see note below for cold-start and ephemeral-disk behavior.)*

---

## How to Run

**Requirements:** Python 3.11+ (tested with full `pytest` suite on **Python 3.12.4** and **Python 3.11.9**). Uses only pinned runtime/test packages in `requirements.txt` (`fastapi`, `uvicorn`, `pydantic`, `pytest`, `httpx`) — no Node.js, no database server, no API keys.

```bash
python run.py
```

`run.py` automatically installs missing dependencies from `requirements.txt`, cleans `data/raw/` into `data/clean/` if missing, computes outlet scores if missing, seeds `data/app.db`, and starts the server.

- **Open in browser:**
  - `http://127.0.0.1:8000` — **BDM Counter App** (Welcome screen with `"Open BDM002's beat"` and live data points; phone `<=599 px` bottom icon tabs + full-screen brief sheet; tablet portrait `600–899 px` bottom tabs + right brief drawer; `>=900 px` header tabs + two-pane layout; `>=1800 px` brief splits into main + side columns; Sand/Ink/Silver/Mist light + dark theme via `app/static/tokens.css`; `manifest.json` + `icon.svg`, no service worker).
  - `http://127.0.0.1:8000/live` — **Live Board** (**read-only, no login**; India-time (IST) visits over single-process SSE with 5s polling fallback + in-memory **DEMO replay**).
  - `http://127.0.0.1:8000/analytics` — **Analytics 2.0 / Insights** (**read-only, no login**; inline SVG tabs: `Overview`, `Outlets`, `BDMs`, `Quality`, URL-hash global filters, `"Table view"` toggles, CSV export, coaching context).
- **Optional flags:**
  - `--as-of-date YYYY-MM-DD` (default `2026-07-31`; also via `AS_OF_DATE` env var) — automatically rebuilds feature scores and re-seeds reference tables whenever the date changes (preserves `new_visits`); shown in the top-right header badge.
  - `--port 8000` (also via `PORT` env var)
  - `--host 0.0.0.0`
  - `--seed-only` — build cleaned CSVs and seed `data/app.db` without starting the server.
  - `--skip-install` — skip the `pip install` check.
  - `--force-rebuild` — re-run cleaning, scoring, and re-seed reference tables (preserves `new_visits`).
- **Docker:** A `Dockerfile` is included (`docker build -t counter-conv . && docker run -p 8000:8000 counter-conv`), **but Docker is not installed on the build machine, so it is untested.**

> **Important — browser geolocation rule:** Modern browsers allow GPS only on **`localhost` / `127.0.0.1` or HTTPS**. Opening this app over a LAN IP on plain `http://192.168.x.x:8000` disables browser geolocation and marks every coordinate-based check-in as **`unverifiable`**.  
> **How to test GPS locally in Chrome:** Open DevTools (`F12`) → **`⋮` Menu → More tools → Sensors** → set **Location** to a custom latitude/longitude (e.g., `10.74378, 79.137785` for `OA0662` in Thanjavur) or choose **Location unavailable** to test GPS failure.

---

### Hosted demo note (Render free tier)

- **Live demo URL:** https://fde-kadaipulse.onrender.com/ *(also `/live` for Live Board and `/analytics` for Insights).*
- The hosted link is a convenience copy. The reliable way to run the project is `python run.py` (see above).
- Render's free tier spins a service down after 15 minutes without traffic and takes about a minute to wake it. It also has no persistent disk, so visits saved in the app are reset whenever the instance restarts. Historical data is rebuilt from `data/raw/` on every start.
- "Today" is India time (IST) everywhere (server, browser, Live Board), so a host in another timezone behaves like a phone in Tamil Nadu.

## Tested

- **Automated tests (`pytest -q`):** **46 tests total** — **43 passed, 3 skipped on Windows** (`time.tzset` POSIX-only) on **Python 3.12.4** (`5.75s`) and **Python 3.11.9** (`5.96s`); the uploaded IST patch also ran the 45-test suite on **Python 3.12.3** (POSIX) under `TZ=UTC`, `America/Los_Angeles`, `Asia/Kolkata`, and `Pacific/Auckland`. Covers all 38 `v1.0–v1.3` tests, 2 `v1.4` tests (`tests/test_v14.py`: zero terracotta hexes, `tokens.css` linked, `manifest.json` `#4D4A42`/`#F5F5F5`, 799-row ranking SHA-256 unchanged `81d761a4e030a6ede2bd28cbe58b9b3c724bea189ce01f7ebda84501205e0935`, `OA0758` display-only rebound wording, `total_beat_value_6m == 2000369000`, Analytics invariants unchanged), and 6 timezone tests (`tests/test_timezone.py`: business day is India time on server and browser, including an OS-independent UTC-`Z` → IST rollover check). *(2 harmless Starlette deprecation warnings on Python 3.12.)*
- **v1.4 light + dark 7-viewport QA & rendered-DOM contrast audit (`scripts/qa_v14_final.py`):** **154/154 views passed** across `360×640`, `390×844`, `768×1024`, `1024×768`, `1366×768`, `1920×1080`, and `2560×1440` in **both light & dark themes** (the full PNG set is not committed to keep the repo small: 11 representative frames are in `docs/screenshots/`, the JSON reports are in `docs/qa/`):
  - **`0` horizontal overflows**, **`0` console errors**, **`0` uncaught exceptions**, **`0` touch tap targets `<48px`** (`360`, `390`, `768`), **`0` rendered-DOM contrast failures** (`<4.5:1` normal / `<3.0:1` large) across every visible text node on all 154 views!
  - **Scrollbars:** max `1` per view; zero document scrollbars on two-pane beat/brief/check-in/saved views (`1024–2560 px`).
  - **Token contrast ratios (`docs/DESIGN.md`):** Light **14/14 PASS** (min `5.69:1`) · Dark **14/14 PASS** (min `7.00:1`). Hard rules verified (`#D4B37D` on mist `1.83:1` forbidden, `#C0C0C0` on mist `1.67:1` forbidden, `#2B2924` on `#D4B37D` `7.29:1` allowed, `#E3C99A` on `#4D4A42` `5.51:1` allowed).
  - **`OA0758` rebound check:** displays `"Rebounded to Rs 16.1L in 2026-07 after Rs 1.3L in 2026-06 — what changed?"` with zero `"Steady partner"` or `"+1150%"`.
- **Legacy regression QA (updated only changed selectors/copy):** `scripts/qa_browser.py` **36/36 passed** · `scripts/qa_v11.py` **4/4 passed** · `scripts/qa_v12.py` **5/5 passed** · `scripts/qa_v13.py` **8/8 passed** · `scripts/release_audit_browser.py` **10/10 passed** (all `console_errors=0, exceptions=0`).
- **Fresh-export startup timing:** Sandbox has no internet access for live PyPI install or remote `git clone` of unmerged branch `v1.4`; prior `v1.3` `git archive` + `--system-site-packages` + `--skip-install` timing was `14.97s` (`run.py` → `/api/health` `3.13s`). Remote fresh-clone + network `pip install` is **NOT RUN** on `v1.4`.
  - **Fresh-clone timing on a clean machine (fill in after your own test):** `___ seconds`
- **Docker:** **Not tested** (Docker is not installed in the test environment).

---

## What I Built and Why

**The problem in the business's terms:** Twelve field reps cover ~820 outlets across Tamil Nadu, yet active billing outlets fell **38.9%** from **457** (Feb 2026) to **279** (Jul 2026) while total revenue stayed roughly flat (**Rs 35.27 Cr → Rs 33.27 Cr**; **Rs 200.04 Cr** total over 6 months). Managers don't trust the current visit log — and reps log badly when logging only serves a manager's audit sheet and gives them nothing useful at the counter.

**Why this flow ("The Counter Conversation"):** It pays the BDM in the first 10 seconds *before* asking them to type anything: pick your name → see your **Top 7** shops (matching the historical median of **7 visits per BDM-day**) plus an **India-time (IST) day tally strip** (`Done`, `Attempts`, `Collected`, `Order units`) and one plain-language opening line per shop → open the Outlet Brief (any **carried-forward promise** from your last app-saved visit, owner, tap-to-call, credit terms, 6-month chart, and last old-log remark labelled `"from old log (not verified)"`) → run an honest GPS check-in and a **5-item checklist tailored to that shop type** (promise follow-up chips live inside existing item 3 — still strictly 5 items) → save with **app-computed duration** (never typed) and tap straight into the next stop. At `600–899 px` the brief opens in a right drawer; at `>=900 px` the beat list stays visible beside the brief and checklist (`max-width: 1440 px` container on desktop; 3-column brief split at `>=1800 px`).

**Options rejected:**
- **Manager visit-audit dashboard:** Gives the BDM zero counter value; invites more bad data entry.
- **Route / map optimiser:** **108** outlets lack coordinates, and grouping pins doesn't fix untrusted counter conversations.

---

## Data Findings (Verified Counts Only)

All numbers come from `scripts/profile_raw.py`, `scripts/deep_dive.py`, `scripts/verify_edits.py`, `scripts/verify_phase2_fixes.py`, and `scripts/clean_data.py` run on untouched `data/raw/`.

- **Raw files (zero rows dropped or merged):** `bdms.csv` (**12**), `outlets.csv` (**820**), `billing-monthly.csv` (**2,142**, incl. **41** zero-unit/zero-value rows), `visit-log.csv` (**5,904**).
- **Visits don't track revenue (`rho ≈ 0`):** Across all 820 outlets, visit count vs 6-month value is **r = -0.0656 / rho = -0.0190** raw, and **r = -0.0227 / rho = +0.0315** excluding the 260 burst visits (billed 492 outlets: **r = -0.0562 / rho = -0.0474**). Example: `OA0708` (Karur, **Rs 2.18 Cr**) received **1** visit in 90 days; Rs 0 outlet `OA0717` received **21** non-burst visits.
- **Duration is unreliable everywhere — not just on closed visits:** Visits marked `"shop closed"` or `"owner not available"` report `>=20 min` on **392 / 787 (49.8%)** non-blank rows — virtually identical to **all other visits (`2,142 / 4,306 = 49.7%`)**. Duration was excluded from scoring.
- **260 off-territory burst visits:** **20** outlets received **exactly 13 visits** from an out-of-territory BDM (**260** of **286** off-territory visits = **90.9%**); **17 of 20** billed Rs 0 and **3** billed Rs 68,000. All 260 are kept in `data/clean/visits_clean.csv` and **excluded from recency/effort features**. Excluding them makes Territory vs modal visiting BDM agree **819 / 819 (100%)**.
- **22 duplicate / nearby pairs (44 unique outlets — `location_ambiguous`):**
  - **20** exact `0.0 m` same-owner coordinate pairs (**40** outlets; 10 carry active billing on the `OA0798..OA0820` tail code).
  - **1** distinct nearby Erode pair (`OA0280` / `OA0620`, **45.3 m**, **2** outlets).
  - **1** no-coordinate **normalised name + phone** pair (`OA0329` / `OA0801`, `Sangeetha Digital`, Madurai, **2** outlets) — GPS alone cannot find this one.
  - Zero rows merged. The **21** duplicate pairs fold into **799** beat entries; for the **4** pairs where both codes billed (`OA0806`/`OA0007`, `OA0815`/`OA0234`, `OA0471`/`OA0810`, `OA0816`/`OA0492`), both are summed on the primary beat row so **total beat value = `Rs 2,000,369,000` (Rs 200.04 Cr exact)**. *(Two additional no-coord tail outlets share name + owner with different phones: `OA0800`/`OA0407` Salem and `OA0814`/`OA0717` Tirunelveli — noted, not folded.)*
- **The brief's "three outlets share a wall in Madurai" was NOT reproduced:** Zero 3-clusters exist at 50 m (or 100 m) anywhere in Tamil Nadu. Madurai has **2 pairs of 2** at `0.0 m` (`OA0099`/`OA0818`, `OA0169`/`OA0812`), and **0** of Madurai's 12 no-coordinate outlets share an owner, phone, or base name with them.
- **Owner name is not unique:** Only **199** unique owner names exist across **820** outlets (**185** repeat; **89** repeat in the same town; `Ravi Krishnan` appears on **6 outlets across 4 towns**). That is why ambiguous check-ins confirm by **outlet name and code**, never owner name.
- **Visit dates are May–Jul 2026 (not Jan–Dec):** Across 4,155 slash-formatted visit dates, `first > 12` = **2,464** and `second > 12` = **0** (proving `DD/MM/YYYY`). All **5,904** visits fall in `2026-05` (1,987), `2026-06` (1,960), and `2026-07` (1,957). **1,508** distinct `day<=12, month<=12` rows stay flagged `visit_date_ambiguous=1`.
- **Other headline checks:** **40** raw town strings → **12** canonical territories (incl. `Mdu`, `Tanjore`, `Nellai`, `Cbe`, `Tiruchirappalli`). **274** outlets (**33.4%**) have a `Status` contradicting actual billing (positive-unit July billing: `Active` **34.4%**, `Inactive` **32.9%**, `Hold` **38.0%**). **89** outlets lack a valid phone (`57` blank, `32` `"0"`). **108** lack coordinates. **108** lack Credit Days. Top **20%** of billing outlets (**98** shops) drive **70.1%** of revenue. **311** never-billed entries score `0.0` at the bottom of the 799-entry beat.

---

## The Score (and Honest Benchmark)

**Formula:** `priority_score = 100 × value_at_stake × lapse_risk × neglect_factor` (calculated in `scripts/build_features_and_score.py`, no ML runtime).

**What it is:** A **value-at-stake prioritiser, NOT a churn predictor.**

**Headline backtest — May-active outlets only (`n=314`, 73 dropped `>=50%` or stopped in Jun–Jul, `23.2%` base rate, `Rs 6.80 Cr` lost revenue; 12-fold Leave-One-Territory-Out CV, May-as-of features only):**

| Method | Hits / 60 | P@5 | P@10 | AUC | Lost Rev Captured (Top 5/BDM) |
|---|---:|---:|---:|---:|---:|
| **Value-only (`total_val_f`)** | 6 / 60 | 0.100 | 0.108 | 0.267 | **46.5%** |
| **Baseline (`value × lapse × neglect`)** | 5 / 60 | 0.083 | 0.117 | 0.308 | **36.7%** |
| Logistic (`p_lr × value`) | 6 / 60 | 0.100 | 0.100 | 0.289 | 33.1% |
| Random top-5 (1,000 draws) | — | 0.231 | — | 0.500 | 18.8% |
| Last-month-drop-only (`-mom`) | 15 / 60 | 0.250 | 0.200 | 0.518 | 16.8% |
| Logistic (`p_lr` only) | **25 / 60** | **0.417** | **0.392** | **0.714** | 6.9% |

- **`value-only` (`46.5%`) beat the baseline (`36.7%`) on lost-revenue captured.**
- **5 vs 6 hits out of 60** is within noise; baseline's `P@5` (`0.083`) is below the `0.232` random base rate.
- **Logistic (`p_lr` alone)** predicts drops far better (`25/60`, `AUC 0.714`) **but selects tiny shops** (`6.9%` revenue captured).
- **Why the baseline ships anyway (no weights re-tuned):** Its one-line reasons give the BDM **something concrete to say at the counter** (`"Orders dropped 74% vs last month"`, `"only 1 visit in 90 days"`, `"missed orders since 2026-03"`), and it is near-tied with `logistic × value` (`36.7%` vs `33.1%`) with zero ML dependencies.

---

## Assumptions

- **Dates:** Slash-formatted dates parsed as `DD/MM/YYYY` based on data evidence (`first > 12`: 2,464 visits / 273 outlets; `second > 12`: 0 in both files). Ambiguous rows keep an explicit flag.
- **Credit Days:** `COD` maps to **`0` credit days** (flagged `cod_mapped_to_0`). Blanks (**108** outlets) are **never imputed** — shown as `"Not recorded — confirm with owner"`.
- **Outlet-to-BDM mapping:** Derived from **normalised `Town` → `bdms.Territory`** (covers all 820 outlets; agrees 819/819 with visit history once the 260 off-territory bursts are excluded).
- **As-of date:** Defaults to **`2026-07-31`** (latest billing month), configurable via `--as-of-date` / `AS_OF_DATE`.
- **GPS check-in constants (`app/config.py`):** `GPS_VERIFIED_RADIUS_M = 150`, `GPS_MAX_RADIUS_M = 250`, `GPS_MAX_ACCURACY_M = 100`, `NEIGHBOUR_RADIUS_M = 50`.
- **Closed / owner-not-available attempts:** Count as an attempt; the outlet stays in today's beat marked **`Revisit`**.
- **Ambiguous confirmations:** 2-button tap showing both outlet names and codes, saved as **`BDM-declared`**.

---

## Left Out

What I deliberately did not build, and why:

| Left out | Why |
|---|---|
| **Authenticated manager workflow / surveillance suite** | In `v1.2/v1.3` we added **read-only, no-login** `/live` (Live Board) and `/analytics` (Insights coaching views) built strictly on existing cleaned data and saved `new_visits` — with zero extra BDM typing. A full login-gated manager approval/alerting workflow remains intentionally out of scope. |
| **Auth / passwords / SSO** | Pilot scope for 12 named BDMs; keeps demo friction zero. Must be added before production rollout. |
| **ML churn model** | Rejected after leak-free backtest (`p_lr` chased tiny shops; `p_lr × value` captured less lost revenue than baseline: `33.1%` vs `36.7%`). |
| **Receivables / "amount owed"** | No invoice-aging or ledger file exists; never fabricate a balance. App shows credit terms and logs `collected_amount_rs`. |
| **Merging duplicate outlet codes** | 10 of 20 `0.0 m` tail codes carry active billing (up to Rs 1.64 Cr). Only Finance can confirm whether they are split billing accounts. |
| **Missing-phone capture form** | Kept checklist strictly `<=5` items in v1; recommended as a quick next step for the **89** outlets missing a valid phone. |
| **Service worker (offline app shell)** | Out of v1 scope. Offline means an **already-loaded page** keeps working and drafts + queued visits survive page reload via `localStorage`. |

---

## Limitations

- **No authentication:** anyone with the URL can select any BDM or view `/live` and `/analytics`.
- **Single-process SSE & DEMO replay:** live updates (`/api/events`) and the Live Board's **in-memory DEMO replay** work for **one uvicorn worker only**; DEMO events are never written to SQLite and are excluded from Analytics and the BDM beat tally. Both `/live` and the BDM beat screen automatically fall back to **5-second HTTP polling** when the stream drops.
- **No continuous location tracking:** GPS is read **once at check-in only** (`getCurrentPosition`), never continuously (`watchPosition` is absent). `Nearby next` uses stored outlet coordinates only (`NEARBY_NEXT_RADIUS_M = 1500.0`).
- **WhatsApp recap (`wa.me`):** opens WhatsApp locally with pre-filled text only for outlets with a valid 10-digit phone; **no message or data is sent by this app.**
- **No service worker:** manifest + icon are included for clean installability metadata, but cold-opening the URL while already offline will not load the app shell.
- **Docker untested:** Docker is not installed on the build machine.
- **Only 6 months of billing (`2026-02..07`)** and **no order-level or receivables data.**
- **Untrusted legacy visit history (`2026-05..07`):** uniform-looking durations, `:00` exact check-in spikes (up to `14.3%` for `BDM007`), **260** off-territory burst rows, and **223** extra same-day duplicate rows.
- **Corrupt browser storage (`cc_outbox_visits` set to a non-array JSON object):** reloading still renders the app safely, though queueing a new offline visit requires clearing site storage.
- **Optional analysis/QA scripts (`scripts/temporal_backtest.py`, `scripts/qa_browser.py`, `scripts/release_audit_browser.py`):** import `numpy`, `scikit-learn`, and `websockets`, which are intentionally omitted from `requirements.txt` because the web app and `pytest` do not need them.
- **Startup error messages for port-in-use / unwritable DB path:** exit with standard uvicorn `Errno 10048` / Python `OSError` messages rather than custom wrappers.

---

## Next Steps

With more time, I would prioritize these items grounded in the current codebase and limitations:

1. **Authentication and HTTPS deployment:** Add login/role-based auth (right now `/`, `/live`, and `/analytics` have no password) and ensure HTTPS hosting so mobile browser geolocation works in the field instead of falling back to `unverifiable` over plain HTTP LAN URLs.
2. **Persistent storage for hosted deployments:** On Render's free tier, `data/app.db` resets on restart/sleep (only `data/raw/` re-seeds). Attaching a persistent disk (via `APP_DB_PATH`) or moving `new_visits` to managed Postgres keeps field logs durable.
3. **Missing-phone capture for 89 outlets:** Add an optional phone-update field outside the 5-item checklist so BDMs can fill in valid 10-digit numbers for the 57 blank and 32 `"0"` phone rows.
4. **Finance review of duplicate / shared-pin pairs:** Export the 21 folded duplicate pairs (especially the 4 both-billed pairs) so Finance can confirm whether they are split billing accounts or duplicates to consolidate.
5. **Multi-worker real-time updates:** `/api/events` SSE and the Live Board's in-memory DEMO replay currently require a single uvicorn worker; scaling past one worker needs shared pub/sub (e.g., Redis) or DB-backed polling.
6. **Service worker for offline cold starts:** `localStorage` keeps drafts and queued visits across reloads on an already-loaded page, but a service worker is needed to load the app shell when already offline.
7. **CI checks and Docker verification:** Run `pytest` automatically on every PR and verify the existing `Dockerfile` (untested here because Docker is not installed).

---

## If I Were on Site Next Week (2-Week Pilot)

- **Who:** Pilot with **2–3 BDMs** — e.g., **1 smaller territory** (`BDM006`, Thanjavur, 51 shops), **1 territory with duplicate/same-pin shops** (`BDM002`, Madurai, 64 entries), and **1 high-value territory** (`BDM005`, Vellore, Rs 24.84 Cr).
- **What to watch (shadow 2 morning routes each):** Can the rep tap through the 5 items one-handed with a customer waiting? How often does GPS fail or exceed `100 m` accuracy inside shop markets? Do reps actually say the `counter_reason` aloud, or ignore it? Which duplicate pairs turn out to be split billing codes vs mistakes?
- **3 measurable success signals:**
  1. **Real-time adoption:** `>= 80%` of weekly target stops logged live in the app (computed duration, zero blank durations vs legacy **13.7%**).
  2. **Trustworthy data delta:** `"shop closed"` / `"owner not available"` visits reporting `>= 20 min` drop from **49.8%** (`392/787`) to **`< 5%`**, and `:00` exact check-ins drift toward random (`~1.7%`).
  3. **Actionable follow-through:** `>= 60%` of slipping/high-value stops record a concrete blocker + help committed or next-order units (vs **38.3%** blank remarks and **9.0%** blank purposes today).
- **What I would add first after shadowing:** (1) Quick missing-phone capture for the **89** uncallable shops, (2) manager SQL/CSV summary of `new_visits` using the 3 pilot signals, and (3) login/auth + HTTPS hosting so real phone GPS always works.

---

## Key Docs & Repo Map

- `run.py` — one-command runner · `app/` — FastAPI + SQLite + SSE + Analytics + KadaiPulse Sand/Ink/Silver/Mist HTML/CSS/JS (`/`, `/live`, `/analytics`, `tokens.css`) · `scripts/` — profiling, cleaning, scoring, backtest, browser QA · `tests/` — 46 pytest checks
- `CLEANING-REPORT.md` — every cleaning rule and row count · `QA-LOG.md` — Phase 5 defects, fixes, screenshots · `docs/screenshots/` — representative screenshots · `docs/qa/` — QA JSON reports · `DEMO-SCRIPT.md` — 5-minute video guide
- `docs/DESIGN.md` · `docs/PROBLEM-FRAMING.md` · `docs/EDA.md` · `docs/INSIGHTS.md` · `docs/DECISIONS.md` · `docs/PHASE3-DESIGN.md` · `docs/ai-notes.md`
