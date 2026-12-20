# AI Notes — Real Corrections, Surprises & Checks

> Honest running log of real mistakes, corrections, and suspicious results encountered while working on this project (Rule 5). Nothing invented.

---

## 2026-12-19 — Phase A & Phase 0+1

### 1. Missing town alias `Mdu` -> `Madurai` in first draft profiler
- **What happened:** My initial draft `TOWN_MAP` in `scripts/profile_raw.py` included `Madras`, `CBE`, `Tiruppur`, `Tiruchirappalli`, `Tanjore`, and `Nellai`, but missed `Mdu`.
- **How it was caught:** The cross-file mapping check printed `Towns not matching any BDM territory: {'Mdu'}` (**16 rows**), which also inflated Madurai's off-territory visits and BDM002's multi-town days (from 11 to 57!).
- **Fix:** Added `"mdu": "Madurai"` to `TOWN_MAP` in `scripts/deep_dive.py` and `scripts/clean_data.py`, and added an explicit assertion in `tests/test_clean_data.py` verifying `town_clean_unique == 12` and `normalize_town("Mdu") == ("Madurai", True)`.

### 2. Zero-unit billing rows inflated "active billing outlets" count
- **What happened:** In `scripts/profile_raw.py`, the monthly loop counted distinct `Outlet Code` rows in `billing-monthly.csv` (`2026-02`: 466, `2026-07`: 285), overlooking that **41 rows** have `Units = 0` and `Value = 0`.
- **How it was caught:** Checking `non_pos_units = 41` in the same script output prompted a follow-up positive-only count.
- **Fix:** Separated total rows from positive-billing outlets in `scripts/clean_data.py` (`is_zero_billing = 1`). Exact positive-billing outlet counts are **457 (Feb)** down to **279 (Jul)** — a **38.9%** drop.

### 3. Brief claim "visit dates spanning Jan–Dec 2026" was actually a date-order trap
- **What happened:** The brief warned that visit dates might span Jan–Dec 2026 despite stating "three months".
- **How it was caught:** Checked `first_gt_12` vs `second_gt_12` across all 4,155 slash-formatted visit dates: `first_gt_12 = 2,464`, `second_gt_12 = 0`, `both_le_12 = 1,691`. Re-simulating US `MM/DD/YYYY` on the `<=12` rows scattered them evenly across `2026-01..2026-12` (114–183 rows/month).
- **Fix:** Enforced evidence-backed `DD/MM/YYYY` parsing (`parse_date_dmy`), placing **all 5,904 visits in `2026-05` to `2026-07`**, while still flagging **1,508** distinct `day<=12, month<=12, day!=month` rows as `visit_date_ambiguous=1`.

### 4. Brief claim "In Madurai three outlets share a wall" did not match coordinates
- **What happened:** Expected a 3-outlet cluster in Madurai within 50 m.
- **How it was caught:** Exact Haversine pairwise distance check (`<=50 m` and `<=1000 m`) found **0 clusters of size 3** anywhere in Tamil Nadu. Instead, Madurai has **2 pairs of size 2** at **0.0 m** (`OA0099`/`OA0818` and `OA0169`/`OA0812`), and statewide there are **21 pairs (42 outlets)** within 50 m — **20 exact `0.0 m` same-owner duplicates/branches** (`OA0798..OA0820` paired with earlier codes, 10 with billing on the tail code!) plus **1** distinct nearby shop pair (`OA0280`/`OA0620` in Erode, **45.3 m**).
- **Fix:** Did NOT merge or drop any pairs; recorded all 21 pairs in `data/clean/shared_wall_pairs.csv` with owner/phone/value columns so check-in flags them honestly and forces owner/conversation confirmation.

### 5. Imprecise denominator in first draft of `docs/PROBLEM-FRAMING.md`
- **What happened:** Wrote `"800 of 820"` outlets matched territory vs modal visiting BDM.
- **How it was caught:** Verified `unvisited_outlets = 1` (`OA0807` has 0 visits).
- **Fix:** Corrected to `"799 of 819 visited outlets (1 outlet, OA0807, has 0 visits)"`.

### 6. PowerShell inline Python quoting error
- **What happened:** A one-liner in PowerShell used escaped double quotes inside an f-string (`b[\"bdm_name\"]`), throwing a `SyntaxError`.
- **How it was caught:** Command exited with code 1.
- **Fix:** Re-ran assigning fields to local variables before printing.

### 7. July status-vs-billing table initially included 6 zero-unit rows
- **What happened:** First draft of `docs/EDA.md` quoted `285` July rows (including 6 `Units=0` rows) in the status breakdown (`Active` 147/421 = 34.9%, `Inactive` 26/73 = 35.6%).
- **How it was caught:** Reviewer asked to recompute from positive-unit outlets only (**279**).
- **Fix:** Recomputed in `scripts/verify_edits.py`: `Active` 145/421 (34.4%), `Dormant` 52/170 (30.6%), `Hold` 30/79 (38.0%), `(blank)` 28/77 (36.4%), `Inactive` 24/73 (32.9%). Updated both `docs/EDA.md` and `docs/PROBLEM-FRAMING.md`.

### 8. Mean visits/day denominator mismatch (`6.47` vs `6.48`)
- **What happened:** `scripts/profile_raw.py` computed mean visits/day (`6.47`) after dropping the 14 rows with blank `Check In` (`5,890 / 911 = 6.4654`).
- **How it was caught:** Reviewer flagged `6.47` vs `5,904 / 911 = 6.4808`.
- **Fix:** Verified in `scripts/verify_edits.py` (all 5,904: **6.48**; non-blank check-in 5,890: **6.47**; excl. 260 bursts 5,644 / 869 days: **6.49**) and stated the exact denominator in `docs/PROBLEM-FRAMING.md`.

### 9. Overstated "closed/unavailable" duration anomaly
- **What happened:** Initially framed `392 / 787 = 49.8%` `>=20 min` as unique to `"shop closed"` / `"owner not available"` visits.
- **How it was caught:** Reviewer requested comparing against all other visits.
- **Fix:** Verified in `scripts/verify_edits.py`: non-closed visits are **2,142 / 4,306 = 49.7%** `>=20 min` — identical! Reframed as **duration is unreliable in general**, not only on closed visits.

### 10. Bonus catch in Madurai no-coordinate check
- **What happened:** While checking whether any of Madurai's 12 no-coordinate outlets shared an owner with the 2 shared-pin pairs (`OA0099`/`OA0818`, `OA0169`/`OA0812`), none matched (`Matches: []`).
- **Unexpected side finding:** Two of those 12 no-coordinate outlets *do* match each other (`OA0329` `Sangeetha Digital` and `OA0801` `SANGEETHA DIGITAL`, both `Ravi Krishnan`, phone `6837618979`) — meaning duplicate detection cannot rely on GPS alone.

---

## 2026-12-19 — Phase 2

### 11. `ValueError` on empty-string numeric fields in `make_counter_reason`
- **What happened:** First run of `scripts/build_features_and_score.py` crashed with `ValueError: could not convert string to float: ''` because `mom`, `mslb`, and `dslv` were stored as `""` instead of `None`.
- **How it was caught:** Script exited with code 1 immediately.
- **Fix:** Checked `not in (None, "")` before `float()`/`int()` conversion.

### 12. Raw percentile ranking pushed Rs 68k dead shops into Thanjavur's Top 5
- **What happened:** First version of `value_at_stake` used `percentile_ranks` across all 820 outlets with a `0.55` exponent. Because **40.0%** of outlets billed Rs 0, a single-unit **Rs 68,000** February shop (`OA0070`, `OA0335`, `OA0469`) got ~0.37 percentile → `0.58` power-scaled value → ranked `#3–#5` in `BDM006` (`score 42.2`) ahead of active multi-lakh/crore accounts.
- **How it was caught:** Inspected the actual Top 5 rows for `BDM002` and `BDM006` instead of trusting summary statistics.
- **Fix:** Switched `value_at_stake` to `0.7 * min(1.0, total_value_6m / territory_p90) + 0.3 * global_positive_only_percentile`, and removed the `0.55` exponent. Re-inspected: Top 5 are now slipping crore/lakh accounts (`OA0215` Rs 1.10 Cr down 74%, `OA0708` Rs 2.18 Cr with 1 visit in 90 days).

### 13. Counter-reason threshold mismatch for `mild_drop` bucket
- **What happened:** `BDM006 #1` (`OA0080`) had `score_bucket = mild_drop` (dropped 15%–25%), yet `make_counter_reason` only triggered the drop message at `<= -0.25`, so it displayed `"Steady partner..."`!
- **How it was caught:** Spot-checked the printed `BDM006` Top 5 output.
- **Fix:** Aligned `make_counter_reason` to `<= -0.15` and added `test_mild_drop_reason_matches_bucket` in `tests/test_scoring.py`.

### 14. ML backtest looked great on `P@5` (`1.000`) while losing 70%+ of revenue impact
- **What happened:** Regularised Logistic Regression hit `P@5 = 1.000` / `AUC = 0.897` on `y_drop50` (`n=492`), which naively looks like a runaway win over baseline (`P@5 = 0.117`).
- **How it was caught:** Checked logistic coefficients (`mslb = +2.233`, `total_val_f = -0.861`), added a 1-feature `months_since_last_bill` benchmark, measured **% of actual lost Rs revenue captured in Top 5 per BDM**, and re-ran on **May-active only (`n=314`)** plus an apples-to-apples **`p_lr × value`** variant.
- **Fix:** Rejected ML in `docs/DECISIONS.md`; on May-active only (headline), baseline captures **36.7%** vs **33.1%** (`p_lr × value`) and **6.9%** (`p_lr` only) of lost revenue in Top 5.

### 15. Owner name is NOT unique — almost caught myself designing owner-name check-in confirmation
- **What happened:** The original brief suggested *"confirm owner name"* for shared-wall check-in confirmation, and I echoed that in Phase A `PROBLEM-FRAMING.md` and `CLEANING-REPORT.md`.
- **How it was caught:** Reviewer requested checking owner-name uniqueness (`scripts/verify_phase2_fixes.py`). Only **199 unique owner names** exist across **820 outlets** (**185** repeat, **89** repeat in the same town; `Ravi Krishnan` is on **6 outlets in 4 towns**!).
- **Fix:** Changed Phase 3 check-in confirmation rule to **Outlet Name or Outlet Code** (NOT owner name) and recorded `D6` in `docs/DECISIONS.md`.

### 16. Imprecise wording "value lost" vs "value at stake" in `INSIGHTS.md`
- **What happened:** First draft of `INSIGHTS.md` could read as if Rs 72.67 Cr was lost revenue.
- **How it was caught:** Reviewer flagged that Rs 72.67 Cr is total 6-month revenue of the 119 slipping/missed shops (**value at stake**), not lost revenue.
- **Fix:** Clarified explicitly in `docs/INSIGHTS.md`.

### 17. All 23 tail outlets `OA0798..OA0820` are duplicates/branches (including 3 with no GPS)
- **What happened:** Earlier proximity rule (`<=50 m`) only caught the **20** tail outlets with coordinates (`0.0 m`).
- **How it was caught:** Ran name+phone matching (`OA0798..OA0820` vs earlier codes) in `scripts/verify_phase2_fixes.py`, which caught `OA0329`/`OA0801` (no GPS, same name & phone). Checking all 23 tail codes showed the other 2 no-GPS tail outlets (`OA0800`/`OA0407` Salem, `OA0814`/`OA0717` Tirunelveli) share name + owner (different phones).
- **Fix:** Added Rule B (normalised name + clean phone) to `scripts/build_features_and_score.py` so **21 pairs** fold into **799** beat entries (billing-history code primary, zero rows merged), and noted the other 2 as unconfirmed suspects in `docs/DECISIONS.md`.

---

## 2026-12-19 — Phase 3 Review & Benchmarks

### 18. Simple `value-only` benchmark beat our baseline on lost-revenue captured
- **What happened:** Before adding `value_only`, `random_top5`, and `last_month_drop_only` benchmarks, our write-up implied the baseline rule was uniquely strong at capturing lost revenue (`36.7%` vs ML `p_lr × value` `33.1%`).
- **How it was caught:** Reviewer requested `value_only`, `random_top5`, and `last_month_drop_only` on the May-active headline slice (`n=314`). Result: **`value_only` captured `46.5%` (vs baseline `36.7%`)** and `baseline` `P@5 = 0.083` (`5/60`) is below the `0.232` random base rate (`AUC = 0.308`).
- **Fix:** Rewrote `D1` in `docs/DECISIONS.md` plainly: baseline is a **value-at-stake prioritiser, not a churn predictor**, and explained honestly why it still ships (explainability, near-tie with `p_lr × value`, and avoiding repeating the exact same 5 biggest shops every week).

### 19. Folded beat ranking originally dropped secondary code's billing from the total
- **What happened:** In the first version of `outlet_priority_ranking.csv`, folding the 21 duplicate pairs left out the secondary code's billing on **4 pairs where both codes had billing** (`OA0806`/`OA0007`, `OA0815`/`OA0234`, `OA0471`/`OA0810`, `OA0816`/`OA0492`), totaling **Rs 48.03L** short of Rs 200.04 Cr!
- **How it was caught:** Reviewer asked to confirm combined billing and test that total beat value equals `Rs 2,000,369,000`.
- **Fix:** Summed both codes into the primary's beat-ranking columns (keeping raw single-code values untouched in `outlets_clean.csv` and `outlet_features.csv` + `total_value_6m_single_code` column). Verified `total_beat_value_6m == 2000369000` and locked it with a `pytest` assertion.

---

## 2026-12-19 — Phase 4

### 20. Hardcoded test timestamp broke `Revisit` badge assertion in `test_app.py`
- **What happened:** `test_api_visit_save_idempotency_declaration_and_revisit` failed on its first run (`AssertionError: assert None == 'Revisit'`) because it posted `saved_at = "2026-07-31T11:01:00+05:30"` while `/api/bdms/{bdm_code}/beat` queries today's system date (`2026-12-19`).
- **How it was caught:** First run of `pytest -v` (1 failed, 17 passed).
- **Fix:** Updated the test timestamps to `datetime.now().astimezone()` so it exercises the real mobile clock path; all **18/18 tests passed**.

---

## 2026-12-19 — Phase 5 QA

### 21. Removed unmeasured "better daily rotation" claim from `DECISIONS.md`
- **What happened:** I argued in `D1` that the baseline provides "better daily rotation" than `value-only` without running a script to measure it.
- **How it was caught:** Reviewer flagged it before Phase 5.
- **Fix:** Removed the claim completely; stated plainly that `value-only` (**46.5%**) beats baseline (**36.7%**) on lost-revenue captured, that **5 vs 6 hits out of 60** is within noise, and that baseline ships because its reasons give the BDM something to say at the counter.

### 22. Stale search debounce wiped out open checklist (`DEF-01`)
- **What happened:** Typing into `#beat-search` and quickly tapping a result allowed the 260 ms `setTimeout` to fire *after* navigation, calling `loadBeat()` and overwriting the open Outlet Brief / Check-In screen!
- **How it was caught:** Real Chromium QA (`16_reload_draft_restored.png` showed the beat screen instead of the restored draft!).
- **Fix:** Commit `84c0154` — cancel `state.searchDebounce` in `stopTimer()` and guard `state.view !== "beat"` after async fetch.

### 23. QA harness subprocess pipe deadlock & `maximumAge` GPS cache (`DEF-04`)
- **What happened:** (a) Our first QA script run piped `uvicorn` stdout/stderr without draining it, causing a classic 64 KB pipe stall on Windows (`OA0280` stuck on `"Loading outlet brief…"`). (b) Tapping `"Refresh GPS reading"` reused a 15-second-old cached GPS position (`maximumAge: 15000`).
- **How it was caught:** Diagnosed timeout in `scripts/qa_browser.py`.
- **Fix:** Redirected QA harness child pipes to `DEVNULL` and fixed **`DEF-04`** in `app/static/app.js` (`maximumAge: forceFresh ? 0 : 15000`, commit `a0532bb`).

### 24. Topbar flex overlap caught only by visual screenshot review (`DEF-07`)
- **What happened:** Automated DOM `scrollWidth === 360` checks **passed**, yet visually opening `10_visit_oa0812_ambig_declared.png` caught `"Meenakshi Traders - Branch"` overlapping underneath the `As of 2026-07-31` badge!
- **How it was caught:** Visually inspecting every screenshot with `read_file`.
- **Fix:** Added `flex: 1` on `.topbar-left` and `min-width: 0; overflow: hidden;` on `.topbar-left > div`.

---

## 2026-12-19 — Final Release Audit

### 25. Committed private working file `AI-USAGE-FACTS.md` in repo root (`RA-01`)
- **What happened:** Phase 6 committed `AI-USAGE-FACTS.md` to the repo root, though it is a private working file for authoring `AI-USAGE.md`.
- **How it was caught:** Release audit Section D.4 check.
- **Fix:** Commit `ed49a28` — `git rm --cached AI-USAGE-FACTS.md`, added to `.gitignore`, removed reference from `README.md`, and added `tests/test_release_hygiene.py`.

### 26. Unpinned `requirements.txt` and missing Python version guard (`RA-02`, `RA-03`)
- **What happened:** `requirements.txt` used `>=` ranges instead of exact `==` pins, and `run.py` had no Python version guard (`README.md` also stated `Python 3.12+` even though `3.11.9` syntax-checks cleanly).
- **How it was caught:** Release audit Sections A.5 and A.6.
- **Fix:** Pinned exact tested versions in `requirements.txt` (`c66de6d`), added `MIN_PYTHON = (3, 10)` guard in `run.py`, updated `README.md`, and added regression tests in `tests/test_release_hygiene.py`.

### 27. Non-array JSON in `cc_outbox_visits` & `--as-of-date` without `--force-rebuild` (`RA-04`, `RA-05`)
- **What happened:** Audit noticed (a) `cc_outbox_visits` set to a JSON object (`{"foo":1}`) recovers cleanly on reload without white-screening, but an offline `push()` would throw unless storage is cleared; (b) `run.py --as-of-date 2026-03-31` without `--force-rebuild` reuses already-built `data/clean/outlet_priority_ranking.csv`.
- **How it was caught:** Release audit Section B & Section E risk sweep.
- **Fix:** Documented plainly under Known Limitations in `README.md` (Medium/Low items, not changed per audit rules).

---

## 2026-12-19 — v1.1 Responsive Shell, Promise Carried Forward, Day Tally & UX Polish

### 28. Duplicate DOM IDs risk in `setPrimaryCta` during responsive split
- **What happened:** While adding `.detail-inline-cta` for tablet/desktop two-pane mode, rendering the primary button (`id="btn-start-visit"` / `id="btn-save-visit"`) in both `#sticky-footer` and `.detail-inline-cta` would have created duplicate IDs in the DOM.
- **How it was caught:** Reviewing the two-pane rendering logic before committing Commit 1 (`40dd53d`).
- **Fix:** Rendered the primary CTA in **one** active slot chosen by `isWide()` (`matchMedia("(min-width: 600px)")`).

### 29. Five stray `[data-promise-status]` listener blocks injected into `app.js`
- **What happened:** A multi-match edit during Commit 2 (`aa86411`) accidentally pasted `elDetail.querySelectorAll("[data-promise-status]")...` (referencing out-of-scope `draft` and `brief`) before `setPrimaryCta` in **five** functions (`loadBdms`, `loadBeat`, `openBrief`, `renderBrief`, `renderSaved`). They never threw at runtime only because `[data-promise-status]` only exists on the Visit screen.
- **How it was caught:** Inspecting `app/static/app.js` while fixing the duplicate Back button, and then adding `assert js.count('querySelectorAll("[data-promise-status]")') == 1` in `tests/test_v11.py` — which caught the 3 additional stray copies after the first 2 were removed!
- **Fix:** Commit `db735c1` removed all 5 stray blocks and kept the regression assertion in `tests/test_v11.py`.

### 30. Duplicate `"Back to Today's Beat"` button on Saved screen when `nextStop` is `null`
- **What happened:** Searching for `OA0812` leaves 1 item in `beatData.outlets`, so after saving, `findNextOutlet()` returns `null` and `nextBtn` becomes `"Back to Today's Beat"` — while `#btn-back-beat-2` rendered a second `"Back to Today's Beat"` button right above it.
- **How it was caught:** Visually inspecting `qa_v11_screenshots/1280x800_04_saved.png` and `768x1024_05_offline_banner.png`.
- **Fix:** Commit `db735c1` gated `#btn-back-beat-2` on `nextStop` being truthy and added a regression test in `tests/test_v11.py`.

### 31. Regression guard and legacy QA selector broke after v1.1 DOM refactor
- **What happened:** (a) `test_qa_regression_guards` expected the exact string `if (state.view !== "beat"`, which changed to `if (!keepDetail && state.view !== "beat") return;` when keeping the right pane open on desktop save; (b) `scripts/qa_browser.py` line 204 queried `#app`, which was renamed to `#shell` in the two-pane layout.
- **How it was caught:** Running `pytest` after Commit 1 and re-running `scripts/qa_browser.py` on `v1.1`.
- **Fix:** Updated the string check in `tests/test_app.py` (Commit 1) and changed `#app` → `#shell` in `scripts/qa_browser.py`; all 36 checks passed.

### 32. Offline banner test in `qa_v11.py` assumed reload worked offline
- **What happened:** First draft of `scripts/qa_v11.py` called `Page.reload` while emulating offline mode, which fails by design because `v1.1` has no service worker.
- **How it was caught:** Checking the no-service-worker requirement before running `qa_v11.py`.
- **Fix:** Tested the offline banner on an already-loaded page by dispatching the browser `offline` event while network emulation was offline.

---

## 2026-12-19 — v1.2 Live Board (SSE), Analytics SVG & BDM Polish

### 33. `test_v12.py` assumed `OA0006` belonged to `BDM006`
- **What happened:** In `test_beat_filters_progress_and_rank_breakdown`, saving a `shop_closed` visit for `OA0006` under `BDM006` returned `[]` for `BDM006`'s `revisit` filter because `OA0006` actually belongs to `BDM009` (Trichy).
- **How it was caught:** Running `pytest` on both Python 3.12.4 and 3.11.9 (`33 passed, 1 failed`).
- **Fix:** Switched the test to `BDM006`'s real no-coordinate outlet `OA0080` (Thanjavur); all 34/34 tests passed on both Python versions.

### 34. `.chip` `"All"` button rendered `44.8×48px` (<48px width target)
- **What happened:** Setting `min-height: 48px` without `min-width: 48px` left the short `"All"` filter chip 3.2px narrower than the 48px tap-target floor on `/`, `/live`, and `/analytics`.
- **How it was caught:** DOM tap-target audit inside `scripts/qa_v12.py` and `scripts/qa_v11.py`.
- **Fix:** Added `min-width: 48px;` on `.chip` in `app/static/styles.css` (`dbafd76`); re-running both QA scripts reported `[]` (zero targets `<48px`).

### 35. Mini-map SVG clipped `0.0 m (same pin)` label by 1 character
- **What happened:** Visual inspection of `qa_v12_screenshots/1024x768_02b_minimap.png` caught `"OA0169: 0.0 m (same pin"` losing the closing `)` against the right edge of the `280×200` SVG `viewBox`.
- **How it was caught:** Opening `1024x768_02b_minimap.png` with `read_file`.
- **Fix:** Widened `renderNeighbourMap()` `viewBox` from `280` to `360` (`max-width: 360px` in CSS, commit `dbafd76`); re-verified unclipped in the new screenshot.

### 36. `qa_v12.py` forgot `Browser.grantPermissions` on the phone tab
- **What happened:** First run of `scripts/qa_v12.py` saved `OA0662` as `unverifiable` instead of `verified` on the Live Board screenshot because `Emulation.setGeolocationOverride` was called without granting geolocation permission for the `BASE` origin.
- **How it was caught:** Visually inspecting `qa_v12_screenshots/1280x800_03_live_board.png` (`Verified: 0`).
- **Fix:** Added `Browser.grantPermissions(["geolocation"])` on the `phone` tab; screenshot now shows all three states (`verified: 1`, `location_ambiguous: 1`, `unverifiable: 1`).

---

## 2026-12-19 — v1.3 Design System, Analytics 2.0, BDM Features & DEMO Replay

### 37. HTTP/1.1 6-connection SSE exhaustion across unclosed tabs in `qa_v13.py`
- **What happened:** On the first run of `scripts/qa_v13.py`, `360x640_light` and `360x640_dark` passed, then `768x1024_light` hung loading `/api/bdms/BDM002/beat` because earlier tabs kept open `EventSource("/api/events")` connections without closing the tab (`/json/close/{tid}`), exhausting Chromium's HTTP/1.1 per-origin connection limit.
- **How it was caught:** Timeout inside `scripts/qa_v13.py` showing `Select an outlet from the beat list` while `loadBeat()` waited on `fetch()`.
- **Fix:** Commit `17f2088` added `beforeunload` `EventSource.close()` cleanup in `app/static/app.js` and `app/static/live.js`, and `close_tab()` in `scripts/qa_v13.py`. All 8/8 viewport × theme runs then passed (`0` overflows, `0` console errors).

### 38. Legacy `qa_v12.py` expected 820 scatter circles on default `/analytics` tab
- **What happened:** Re-running `scripts/qa_v12.py` passed the two-window live SSE test (`rows=3`) but timed out on `/analytics` waiting for `.svg-chart circle === 820`, because Analytics 2.0 moved the scatter chart onto the **`Outlets`** tab (`data-tab="outlets"`).
- **How it was caught:** Re-running `scripts/qa_v12.py` regression suite after `v1.3`.
- **Fix:** Updated `scripts/qa_v12.py` to click `[data-tab="outlets"]` before asserting 820 scatter dots.

### 39. `"Manager dashboard"` wording contradiction in `README.md`
- **What happened:** `README.md` still listed `"Manager dashboard"` under *"What I left out"* even after read-only, no-login `/live` and `/analytics` coaching pages shipped in `v1.2`/`v1.3`.
- **How it was caught:** `v1.3` UI audit & corrections checklist.
- **Fix:** Reworded the left-out row to `"Authenticated manager workflow / surveillance suite"` and noted plainly that `/live` and `/analytics` are read-only, have no login, and exist for coaching context.

---

## 2026-12-19 — v1.4 Sand / Ink / Silver / Mist Visual & UX Pass

### 40. Bulk `#ffffff` → `var(--surface)` broke dark/accent button contrast
- **What happened:** During the `v1.4` token pass, replacing hardcoded `#ffffff` with `var(--surface)` turned button text on dark/sand fills (`.btn-call`, `.chip.active`, `.icon-btn`) into `--surface` (`#2A2722` in dark mode).
- **How it was caught:** Post-replace `Select-String` scan of `app/static/styles.css`.
- **Fix:** Mapped those 7 lines explicitly to semantic ink tokens (`--primary-ink`, `--topbar-ink`, `--score-ink`, or `--ink`) in commit `69437fc`.

### 41. Duplicate CSS blocks from multi-match `edit_file`
- **What happened:** An `edit_file` targeting `@media (prefers-reduced-motion: reduce)` matched 3 occurrences in `styles.css` and inserted duplicate `.kp-welcome*` and `.kp-beat-summary*` blocks.
- **How it was caught:** Inspecting `git diff` immediately after the edit.
- **Fix:** Deduplicated via Python so `styles.css` retains a single definition of each block.

### 42. PowerShell 5.1 quoting mangled inline `python -c` commands
- **What happened:** Nested double quotes inside `python -c "..."` failed with `SyntaxError` under Windows PowerShell 5.1.
- **How it was caught:** Command exit code `1`.
- **Fix:** Used dedicated `.py` scripts, `edit_file`, or `Select-String` instead of deeply quoted inline Python.

### 43. `OA0758` showed `"Volatile"`, `"Steady partner"`, and `"+1150%"` together
- **What happened:** Raw data for `OA0758` (Prime Mobile, Madurai) jumped from June `Rs 1,29,000` (1 unit) to July `Rs 16,12,000` (`+1149.6%`). The CSV `counter_reason` labelled it `"Steady partner"` alongside the `"Volatile"` tag.
- **How it was caught:** User visual review + raw CSV inspection.
- **Fix:** Display-only override in `app/main.py` (`_build_talk_track`) and `app/static/app.js` (`isReboundOutlet` / `formatCounterReason`, commit `8058431`) showing `"Rebounded to Rs 16.1L in 2026-07 after Rs 1.3L in 2026-06 — what changed?"`. Ranking CSV, scores, and ranks stayed untouched (799-row SHA-256 unchanged: `81d761a4e030a6ede2bd28cbe58b9b3c724bea189ce01f7ebda84501205e0935`).

### 44. Residual old hexes and jargon in `app.js` and `analytics.js`
- **What happened:** `app.js` still had hardcoded blue/amber/white hexes in the inline mini-map (`#d97706`, `#2563eb`, `#ffffff`) and billing sparkline (`#1d4ed8`, `#60a5fa`, `#cbd5e1`, `#0f172a`, `#334155`), plus `"Polling every 5s (no SSE)"`. `analytics.js` still had `"terracotta-highlighted"` copy and `#a89f92`/`#6b6156` dots/cells.
- **How it was caught:** Repo-wide hex and jargon `Select-String` scan before final commit (`759d772`).
- **Fix:** Replaced all of them with CSS variables (`--chart-1..4`, `--primary`, `--ochre`, `--muted`, `--hairline`, `--surface-alt`) and plain labels (`"sand-highlighted"`, `"Refreshing every 5s (auto-backup)"`).

### 45. QA script false negatives caught before trusting results
- **What happened:** In `scripts/qa_v14_final.py`, (a) clearing `localStorage` *after* navigating to `/` let `"Last used"` render on `360x640_dark`; (b) `app.main:app` with env var hung instead of `create_app()`; (c) theme key was `kp_theme` instead of `cc_theme`; (d) hash-only `Page.navigate("/analytics#tab=bdms")` stayed on the `Overview` tab; and (e) clicking `[data-confirm]` and `#btn-save-visit` synchronously skipped a short DOM update.
- **How it was caught:** Self-assertions (`assert "Last used" not in w_txt`) and visually opening `1366x768_light_analytics_bdms.png` with `read_file`.
- **Fix:** Fixed all 5 in `scripts/qa_v14_final.py` and re-ran the full 154-view sweep with DOM tab markers asserted; visually re-verified `outlets`, `bdms`, and `quality` screenshots.

### 46. Dark-mode chart adjacent pair luminance closeness
- **What happened:** Computing WCAG contrast between adjacent stacked-bar tones showed dark-mode `--chart-1` (`#C0C0C0`, General Trade) vs `--chart-2` (`#D4B37D`, Mobile Specialist) is **`1.09:1`** (light-mode `MS #D4B37D` vs `MY #8C887D` is `1.78:1`, `MY` vs `PR #C0C0C0` is `1.95:1`).
- **How it was caught:** Running the explicit Python chart-pair contrast script on `tokens.css`.
- **Fix:** Documented honestly in the report; stacked bars use a **2px gap**, visible legend, and hover/focus tooltips so segments are never distinguished by hue alone.

### 47. The hosted app used the server's clock for "today" (found only after deploying)
- **What happened:** The app computed `visit_date` with server-local time (`saved.astimezone()`, `datetime.now()`), while the browser sent its own local date. All tests passed because they ran on a Windows machine set to IST. On Render (UTC) the two dates disagreed between 00:00 and 05:30 IST, so the day tally stayed at 0, the Live Board stayed empty, and Done/Revisit badges (same date logic) did not appear.
- **How it was caught:** User report from the live site (0/7 always, no live updates). Reproduced locally by saving the same visit under `TZ=UTC` and `TZ=Asia/Kolkata`: 0 attempts counted vs 1.
- **Fix:** One business clock (IST, fixed UTC+05:30) in `app/config.py`, used by the server (`business_today()`, `astimezone(BUSINESS_TZ)`) and by the browser (`Intl.DateTimeFormat` with `Asia/Kolkata`). Added `tests/test_timezone.py` (fails on the old logic under UTC and America/Los_Angeles, passes now) and updated four older test files that assumed the host-local date. Full suite: 45 passed under UTC, America/Los_Angeles, Asia/Kolkata and Pacific/Auckland.

### 48. Extra catches when integrating `kadaipulse-fix.bundle` into `deploy/render`
- **What happened:** Auditing the uploaded bundle (`6e9c7bd` + `bbc121e`) before committing caught five small gaps: (a) `app/static/live.js` `fmtTime()` called `toLocaleTimeString()` without `timeZone: "Asia/Kolkata"`; (b) the `Intl.DateTimeFormat` fallback in `app.js`/`live.js` used local `getTimezoneOffset()` instead of pure UTC+05:30 ISO conversion; (c) `README.md` said `10 representative frames` while `docs/screenshots/` contained `11` PNGs; (d) `.gitignore` had a redundant `qa_v14_screenshots/*.png` line alongside `qa_v1*_screenshots/`; and (e) `tests/test_timezone.py`'s rollover check skipped entirely on Windows because `time.tzset` is POSIX-only.
- **How it was caught:** Auditing `Select-String` across `app/static/` for date/time calls, listing `docs/screenshots/*.png`, inspecting merged `.gitignore`, and running `pytest -q` on Windows.
- **Fix:** Pinned `fmtTime()` to `Asia/Kolkata`, simplified the fallback to `new Date(Date.now() + 330 * 60000).toISOString().slice(0, 10)`, updated `README.md` (`11` frames, `46` tests total with Windows `43 passed, 3 skipped` stated plainly), removed the duplicate `.gitignore` line, and added an OS-independent UTC-`Z` → IST rollover test in `tests/test_timezone.py`.
