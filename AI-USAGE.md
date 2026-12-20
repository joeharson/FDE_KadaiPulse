# AI Usage

## Tools Used

- **Google Antigravity** (agentic IDE coding assistant) — primary assistant used across data profiling, cleaning, scoring, app development (`v1.0`–`v1.4`), automated tests, browser QA, Render config, and documentation.
- **Claude (Anthropic)** — used for structured instructions/prompts, content optimization, analysis/review, and for the India-time (`IST`) business-clock fix and repository cleanup (`6e9c7bd`, `bbc121e` on `main`).

## What I Had Them Do

### Google Antigravity
- **Data profiling and cleaning (`scripts/profile_raw.py`, `scripts/deep_dive.py`, `scripts/clean_data.py`):** Verified raw CSV schemas, town spelling variants, `DD/MM/YYYY` date ambiguity, zero-unit billing rows, duration distributions, off-territory burst visits, and duplicate/nearby outlet pairs without editing `data/raw/`.
- **Feature engineering, scoring, and backtest (`scripts/build_features_and_score.py`, `scripts/temporal_backtest.py`):** Built the outlet-level feature table, transparent weighted rule-based priority score with one-line counter reasons, and leak-free temporal backtest comparing baseline vs logistic regression, `value-only`, `random`, and `last-month-drop-only`.
- **Application build (`run.py`, `app/`):** Built the FastAPI + SQLite + single-process SSE backend, GPS check-in rules (`verified` / `location_ambiguous` / `unverifiable`), type-specific 5-item checklists, carried-forward promise flow, responsive KadaiPulse UI (`/` Beat, `/live` Live Board with in-memory DEMO replay, `/analytics` 4-tab inline SVG Insights, Sand/Ink/Silver/Mist light/dark theme in `app/static/tokens.css`), `Dockerfile`, `render.yaml`, and `.python-version`.
- **Tests and QA (`tests/`, `scripts/qa_browser.py`, `scripts/qa_v11.py`, `scripts/qa_v12.py`, `scripts/qa_v13.py`, `scripts/qa_v14_final.py`, `scripts/release_audit_browser.py`):** Wrote pytest checks (`46` tests total on `main`), ran multi-viewport headless Chromium QA including the 154-view `v1.4` sweep and rendered-DOM contrast audit, and logged defects and fixes in `QA-LOG.md`.
- **Documentation (`docs/`, `CLEANING-REPORT.md`, `DEMO-SCRIPT.md`, `README.md`):** Drafted problem framing, EDA, insights, decision records, design tokens, and handoff docs grounded in script outputs; recorded real mistakes in `docs/ai-notes.md`.

### Claude (Anthropic)
- **Instructions and prompts:** Helped break down the task requirements into clear, phased instructions, review checklists, and acceptance criteria used to guide the build.
- **Analysis and review:** Helped review intermediate outputs, challenge assumptions, verify data findings/trade-offs, and spot gaps between phases.
- **Content optimization:** Helped tighten and polish written content (wording, plain-language labels, structure, and documentation clarity) for non-technical reviewers.
- **Timezone fix and repo cleanup (`6e9c7bd`, `bbc121e`):** Identified and patched the UTC-vs-IST `"today"` mismatch for cloud hosting (`BUSINESS_TZ` / `business_today()` in `app/config.py`, `Intl.DateTimeFormat` with `Asia/Kolkata` in `app.js` and `live.js`, `tests/test_timezone.py`) and removed duplicate root CSVs and bulky QA PNGs (retaining 11 representative frames in `docs/screenshots/` and 5 JSON reports in `docs/qa/`).

## One Place the AI Was Wrong

**Raw percentile ranking pushed Rs 68,000 inactive shops into Thanjavur's Top 5** (logged as entry `#12` in `docs/ai-notes.md`).

- **What went wrong:** In the first version of `scripts/build_features_and_score.py`, `value_at_stake` used `percentile_ranks` across all 820 outlets with a `0.55` exponent. Because **40.0%** of outlets billed **Rs 0**, a single-unit **Rs 68,000** shop from February (`OA0070`, `OA0335`, `OA0469`) received roughly a `0.37` percentile, which became `0.58` after power scaling — placing those tiny, inactive shops at **`#3–#5`** in Thanjavur (`BDM006`, score **`42.2`**) ahead of active multi-lakh and crore accounts.
- **How it was caught:** Manual row-level review of the actual Top 5 beat outputs for `BDM002` and `BDM006` instead of trusting summary statistics or passing script exits.
- **How it was fixed:** Replaced `value_at_stake` in `scripts/build_features_and_score.py` with:
  ```python
  ratio_p90 = min(1.0, v6 / max(1.0, terr_p90[f["town"]]))
  vas = 0.7 * ratio_p90 + 0.3 * global_pos_rank_map[i]
  ```
  and removed the `0.55` exponent. Re-inspecting the output confirmed Top 5 surfaced high-value slipping/neglected accounts (such as **`OA0215`**, Rs 1.10 Cr down 74%, and **`OA0708`**, Rs 2.18 Cr with 1 visit in 90 days), locked in by `tests/test_scoring.py` (`test_priority_score_ordering_prefers_high_value_slipping`).

*(Other real mistakes caught and fixed during the build are logged in `docs/ai-notes.md`, including the UTC-vs-IST hosted-date bug in `#47`, the missing `Mdu` → `Madurai` town alias in `#1`, non-unique owner names in `#15`, `OA0758`'s contradictory rebound wording in `#43`, and `DEF-01`..`DEF-07` from `360×640` browser QA.)*
