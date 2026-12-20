# Phase 5 — QA Log

**ROLE: QA Engineer**

> Executed against a fresh temporary SQLite DB (`data/app.db` never polluted during browser QA).  
> Viewport: **360×640**, `mobile=True`, `deviceScaleFactor=2` via locally installed **`chromium-1148`** driven over Chrome DevTools Protocol (`scripts/qa_browser.py`) — zero external downloads needed.

---

## 1. Summary Result

- **Browser QA (`python scripts/qa_browser.py`):** **36 PASS, 0 FAIL**, `console_errors = 0`, `exceptions = 0`, **0 horizontal overflows** (`scrollWidth == 360` across every screenshot).
- **Automated unit / API / regression suite (`pytest -v`):** **19 passed, 0 failed** (2 harmless Starlette `httpx` deprecation warnings).
- **Screenshots:** Originally saved in `qa_screenshots/` (18 PNGs + `qa_report.json`). The PNGs are no longer committed; the JSON report is in `docs/qa/`.
- **Docker:** **`Dockerfile` is untested** — `docker` is not installed on this machine (`shutil.which('docker') == None`).
- **Fresh-export clean-venv startup timing:**
  - Export method: `git archive --format=zip HEAD` (note: `git clone .` hit a Windows sandbox `msys-2.0.dll` `sh.exe` error `0xC0000022`).
  - `data/clean/` deleted before boot so `run.py` rebuilt cleaning + scoring + SQLite seeding from `data/raw/`.
  - `venv` created with `--system-site-packages` and run with `--skip-install` (no PyPI network inside sandbox).
  - **Timings:** `git_archive_extract = 0.33s`, `venv = 12.08s`, **`run.py` (clean + score + seed + serve) → `/api/health` 200 = `2.27s`**, **total = `14.69s`**.
  - **Cross-platform venv check:** `run.py` uses **`sys.executable`** everywhere (never hardcodes `Scripts/python.exe` or `bin/python`), so it works on Windows, macOS, and Linux.

---

## 2. Defects Found & Fixed (Each in Its Own Small Commit)

| ID | Severity | Defect Found | How Caught | Fix & Commit | Regression Guard |
|---|---|---|---|---|---|
| **`DEF-01`** | **High** | Stale `#beat-search` 260 ms debounce fired *after* opening Outlet Brief / Check-In, calling `loadBeat()` and kicking the BDM out of their checklist back to the beat list | Browser QA step 6 (`16_reload_draft_restored.png` showed the beat screen instead of the restored draft!) | `84c0154` — stored `state.searchDebounce`, cleared it in `stopTimer()`, and guarded `if (state.view !== "beat" \|\| state.bdmCode !== bdmCode) return;` after `await fetch(...)` | `tests/test_app.py::test_qa_regression_guards` |
| **`DEF-02`** | Low | Search input placeholder `"Search shop name, code (e.g. OA0662), type"` clipped mid-text at 360px | Visual review of `02_beat_top7_bdm006.png` | `fe0026e` — shortened to `"Search name, code, or type"` | `tests/test_app.py::test_qa_regression_guards` |
| **`DEF-03`** | Low | Sticky footer `rgba(255,255,255,0.96)` let scrolled text faintly bleed behind the CTA in bright sun | Visual review of `04_brief_oa0662.png` & `05_visit_verified.png` | `3fd84e1` — switched to solid `#ffffff` | `tests/test_app.py::test_qa_regression_guards` |
| **`DEF-04`** | Medium | Tapping `"Refresh GPS reading"` reused `maximumAge: 15000`, serving a stale cached fix for 15 seconds | Browser QA step 9 (`15_gps_far_over_250m` timed out waiting for updated `445 m` fix) | `a0532bb` — added `forceFresh` param (`maximumAge: forceFresh ? 0 : 15000`) wired to Refresh GPS button | `tests/test_app.py::test_qa_regression_guards` |
| **`DEF-05`** | Medium | Offline save confirmation blindly displayed `Check-in: unverifiable` even if the BDM had a green `Verified` GPS fix right before network dropped | Code audit during Phase 5 QA | `eda0d7c` — computes local preview status (`verified (pending sync)` / `location_ambiguous` / `unverifiable (pending sync)`) | `tests/test_app.py::test_qa_regression_guards` |
| **`DEF-06`** | Medium | On folded duplicate pairs (`OA0815`/`OA0234`), when the BDM tapped the secondary code button, S5 Saved screen didn't explicitly show **which `outlet_code` record stored the visit** vs `confirmed_outlet_ref` | Phase 5 QA check on `OA0815`/`OA0234` | `c89607d` — added amber confirmation banner showing `Saved under record: OA0815` AND `Confirmed at counter: OA0234 — Big C Infotech (BDM-declared)` | `tests/test_app.py::test_qa_regression_guards` + `12_saved_oa0815_secondary_tap.png` |
| **`DEF-07`** | Medium | Long topbar title (`Meenakshi Traders - Branch`) overlapped underneath the `As of 2026-07-31` badge at 360px | Visual review of `10_visit_oa0812_ambig_declared.png` | `315a4ab` — added `flex: 1` on `.topbar-left` and `min-width: 0; overflow: hidden;` on `.topbar-left > div` | `tests/test_app.py::test_qa_regression_guards` + refreshed `10_visit_oa0812_ambig_declared.png` |

---

## 3. Scenario Coverage Matrix (Real Rows + Failure Cases)

| Scenario | Real Row / Input | Result | Screenshot |
|---|---|---|---|
| BDM picker & fewest beat entries | `BDM006` (**51 shops**), `As of 2026-07-31` | PASS | `01_bdm_picker.png` |
| Top 7 default beat | `BDM006` (Thanjavur) | PASS | `02_beat_top7_bdm006.png` |
| Empty search state | `"ZZZZNONEXISTENT"` | PASS | `03_empty_search.png` |
| `V00002` / `OA0662` brief | `Thanjavur`, `"Not recorded — confirm with owner"`, no fake balance | PASS | `04_brief_oa0662.png` |
| Verified GPS case | `OA0662`, `11 m`, `±22 m` (`<=150 m`, `<=100 m`) | PASS | `05_visit_verified.png` |
| Reload mid-checklist | Draft note `'Reload test note'` + Resume CTA | PASS | `16_reload_draft_restored.png` |
| Owner-not-available → `Revisit` | `OA0662` saved, stays in beat marked `Revisit` | PASS | `06_saved_oa0662_revisit.png` |
| No valid phone | `OA0011` (`raw='0'`), disabled button + Status mismatch note | PASS | `07_brief_no_phone_oa0011.png` |
| No-coordinate non-duplicate | `OA0006` (Trichy) → `Unverifiable` | PASS | `08_visit_no_coords_oa0006.png` |
| No-coordinate duplicate | `OA0329` / `OA0801` (Madurai) → `Location ambiguous`, 2 buttons | PASS | `09_visit_oa0329_ambig.png` |
| `0.0 m` duplicate pair | `OA0812` / `OA0169` (Madurai) → `BDM-declared` | PASS | `10_visit_oa0812_ambig_declared.png` |
| Erode `45.3 m` neighbour pair | `OA0280` / `OA0620` → `Location ambiguous`, 2 buttons | PASS | `11_visit_oa0280_erode_45m.png` |
| Both-billed folded pair | `OA0815` / `OA0234`, tapped `OA0234` → SQLite row: `('OA0815', 'OA0234 — Big C Infotech', 'BDM-declared')` | PASS | `12_saved_oa0815_secondary_tap.png` |
| GPS permission denied | Mocked code `1` → `Unverifiable` | PASS | `13_gps_denied.png` |
| GPS accuracy `> 100 m` | `±145 m` → `Unverifiable (low accuracy)` | PASS | `14_gps_low_accuracy.png` |
| GPS distance `> 250 m` | `~445 m` → `Unverifiable` | PASS | `15_gps_far_over_250m.png` |
| Offline mid-visit → reconnect | Queued offline, synced on reconnect → **exactly 1 row** in SQLite | PASS | `17_offline_mid_visit_sync.png` |
| Double-tap Save | Rapid double click on `OA0796` → **exactly 1 row** in SQLite | PASS | *(DB asserted)* |
| Long outlet name stress | 78-char title at 360px → `scrollWidth = 360`, zero overflow | PASS | `19_long_names_stress.png` |
| `AS_OF_DATE` override | `AS_OF_DATE=2026-06-30` → `/api/health` returns `2026-06-30` | PASS | *(API asserted)* |

---

## 4. What Could Not Be Run / Remaining Notes
- **`Dockerfile` untested:** Docker CLI is not installed on this machine.
- **Full `git clone .` and live PyPI `pip install` inside clean venv:** Sandbox blocks `sh.exe` msys object creation during local `git clone .` and has no internet access; tested clean rebuild instead via `git archive HEAD` + `venv --system-site-packages` + `run.py --skip-install` (with `data/clean/` deleted!).
- **Harmless warning:** `pytest` prints 2 Starlette `DeprecationWarning`s about `httpx` vs `httpx2`.
- **No service worker** (by Phase 3 design): cold-loading `/` while already offline will not work; only already-loaded pages keep working offline.
