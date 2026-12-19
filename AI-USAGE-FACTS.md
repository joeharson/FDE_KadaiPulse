# AI Usage Facts (Source Material for `AI-USAGE.md`)

> Compiled directly from `docs/ai-notes.md` — every real mistake, correction, or surprise encountered during the build. Nothing invented. Use this to write your own `AI-USAGE.md`.

---

## Top 3 Best "AI Was Wrong and I Caught It" Candidates

1. **Rank #1 — Entry #12: Raw percentile bug put Rs 68,000 dead shops into Thanjavur's Top 5**
   - *Why it shines in an interview:* Classic AI/data mistake that passes unit checks and looks fine in averages, caught only by reading actual output rows. Concrete before/after (`OA0070`/`OA0335`/`OA0469` at `Rs 68,000`, score `42.2` → `OA0215` `Rs 1.10 Cr` down `74%` and `OA0708` `Rs 2.18 Cr` with `1` visit).
2. **Rank #2 — Entry #18: Simple `value-only` beat our weighted baseline on lost revenue captured (`46.5%` vs `36.7%`)** (paired with **Entry #21**: removing unmeasured `"better daily rotation"` claim)
   - *Why it shines:* Shows intellectual honesty — not defending a custom score or ML model once apples-to-apples benchmarks (`value-only`, `random`, `last-month-drop`, `p_lr × value`) are run.
3. **Rank #3 — Entry #15: Owner name is NOT unique (almost copied the brief's unsafe check-in confirmation)**
   - *Why it shines:* Shows challenging the brief itself with data (`199` unique owner names across `820` outlets; `Ravi Krishnan` on `6` outlets in `4` towns) and changing product design before shipping.

---

## Complete List of All 24 Entries from `docs/ai-notes.md`

| # | Phase | What Happened | How It Was Caught | Fix |
|---:|---|---|---|---|
| **1** | A / 0+1 | Initial draft `TOWN_MAP` missed `Mdu` → `Madurai` (16 rows), inflating Madurai off-territory visits and BDM002 multi-town days (11 → 57) | Cross-file check printed `unmatched_terr = {'Mdu'}` | Added `"mdu": "Madurai"` + pytest assertion (`town_clean_unique == 12`) |
| **2** | A / 0+1 | First monthly billing count (`466` Feb, `285` Jul) included **41** zero-unit/zero-value rows | Noticed `non_pos_units = 41` in profiler output | Added `is_zero_billing` flag; true positive-billing counts: **457 → 279** (`-38.9%`) |
| **3** | A / 0+1 | Brief warned visits spanned Jan–Dec 2026 | Checked `first>12` (`2,464`) vs `second>12` (`0`) across 4,155 slash dates; simulated US `MM/DD` bug | Enforced evidence-backed `DD/MM/YYYY` parsing (all 5,904 visits in May–Jul 2026; 1,508 flagged ambiguous) |
| **4** | A / 0+1 | Brief claimed "three outlets share a wall in Madurai" | Exact Haversine check (`<=50 m` and `<=1000 m`) found **0** 3-clusters; found 2 pairs of 2 at `0.0 m` in Madurai and 21 `<=50 m` pairs statewide | Logged as different/unexplained; stored all 21 pairs in `shared_wall_pairs.csv` without merging |
| **5** | A / 0+1 | Wrote `"800 of 820"` outlets matched territory vs modal visit | Verified `unvisited_outlets = 1` (`OA0807` has 0 visits) | Corrected to `"799 of 819 visited outlets (1 unvisited)"` |
| **6** | A / 0+1 | PowerShell inline Python f-string quoting threw `SyntaxError` | Command exited with code 1 | Assigned dict fields to local variables before printing |
| **7** | 1 rev | July status-vs-billing table included 6 zero-unit rows (`285` total) | Reviewer asked to recompute from positive-unit outlets only (`279`) | Recomputed in `scripts/verify_edits.py` (`Active` 34.4%, `Inactive` 32.9%, `Hold` 38.0%) |
| **8** | 1 rev | Mean visits/day printed `6.47` (excluded 14 blank check-in rows) | Reviewer flagged `6.47` vs `5,904 / 911 = 6.4808` | Verified all denominators (`6.48` all, `6.47` non-blank check-in, `6.49` excl. bursts) |
| **9** | 1 rev | Overstated closed/unavailable `>=20 min` (`49.8%`) as unique to closed visits | Reviewer asked to compare vs all other visits | Verified non-closed visits are **49.7%** (`2,142/4,306`) — duration is unreliable in general |
| **10** | 1 rev | Checked Madurai's 12 no-coordinate outlets against shared-pin pairs | `Matches: []` — bonus catch found `OA0329` & `OA0801` share owner `Ravi Krishnan` and phone `6837618979` | Logged side finding; led to Rule B name+phone detection |
| **11** | 2 | `make_counter_reason` crashed with `ValueError: could not convert string to float: ''` | First run of `scripts/build_features_and_score.py` exited with code 1 | Checked `not in (None, "")` before conversion |
| **12** | 2 | Raw percentile rank (`** 0.55`) pushed **Rs 68,000** Feb shops (`OA0070`, `OA0335`, `OA0469`, score `42.2`) into Thanjavur Top 5 | Inspected actual Top 5 rows instead of trusting summary metrics | Switched to `0.7 × (val / territory_p90) + 0.3 × positive-only global percentile`; removed exponent |
| **13** | 2 | `BDM006 #1` (`OA0080`, bucket `mild_drop`) displayed `"Steady partner..."` because reason checked `<= -0.25` instead of `<= -0.15` | Spot-checked printed `BDM006` Top 5 | Aligned reason threshold to `<= -0.15` + added unit test |
| **14** | 2 | ML backtest looked strong on `P@5` (`1.000`, `AUC 0.897`) while losing >70% of revenue impact | Checked coefficients (`mslb = +2.233`, `total_val_f = -0.861`), added `mslb`-only rule, May-active slice, and `p_lr × value` | Rejected ML; baseline captures **36.7%** vs **33.1%** (`p_lr × value`) and **6.9%** (`p_lr`) on May-active |
| **15** | 2 rev | Echoed brief's `"confirm owner name"` idea for shared-wall check-in | Reviewer asked to check uniqueness (`scripts/verify_phase2_fixes.py`): only **199** unique owners across **820** outlets (`Ravi Krishnan` on **6** in **4** towns) | Switched check-in confirmation to **Outlet Name / Code** (2-button tap, `BDM-declared`) |
| **16** | 2 rev | Wording in `INSIGHTS.md` implied `Rs 72.67 Cr` was lost revenue | Reviewer flagged it | Clarified as 6-month revenue (**value at stake**) of the 119 slipping/missed shops |
| **17** | 2 rev | Proximity rule (`<=50 m`) missed 3 no-coordinate tail duplicates among `OA0798..OA0820` | Ran name+phone matching (`OA0798..OA0820` vs earlier codes) | Added Rule B (`OA0329`/`OA0801` folded → **21** pairs / **799** beat entries; noted `OA0800`/`OA0407` and `OA0814`/`OA0717`) |
| **18** | 3 rev | Missed comparing baseline against `value-only`, `random`, and `last-month-drop-only` | Reviewer requested all 3 benchmarks on May-active (`n=314`) | Found **`value-only` (`46.5%`) beats baseline (`36.7%`)**; rewrote `D1` plainly as value-at-stake prioritiser |
| **19** | 3 rev | Folding 21 duplicate pairs left secondary billing off **4 both-billed pairs** (`Rs 48.03L` short of `Rs 200.04 Cr`) | Reviewer asked to sum both codes & test exact total | Combined on primary beat row (raw rows untouched); `pytest` locks `2,000,369,000` |
| **20** | 4 | Hardcoded `2026-07-31` timestamps in `test_app.py` broke `Revisit` badge test (server queries today's clock) | First `pytest -v` run failed (1 failed, 17 passed) | Updated test to use `datetime.now().astimezone()` → 18/18 passed |
| **21** | 5 pre | Wrote unmeasured `"better daily rotation"` claim in `DECISIONS.md` | Reviewer flagged it | Removed claim; stated baseline ships for its counter-ready reasons |
| **22** | 5 QA | Stale `#beat-search` 260 ms debounce fired after navigation, kicking user out of checklist (`DEF-01`) | Browser QA `16_reload_draft_restored.png` showed beat list instead of draft | Commit `84c0154` — cancel debounce in `stopTimer()` + guard `state.view !== "beat"` |
| **23** | 5 QA | QA script pipe deadlock on Windows + `"Refresh GPS reading"` reused `maximumAge: 15000` (`DEF-04`) | Diagnosed timeouts in `scripts/qa_browser.py` | Set child pipes to `DEVNULL` and `forceFresh` (`maximumAge: 0`, commit `a0532bb`) |
| **24** | 5 QA | Automated `scrollWidth === 360` passed, yet topbar title overlapped `As of 2026-07-31` badge (`DEF-07`) | Visual inspection of `10_visit_oa0812_ambig_declared.png` | Commit `315a4ab` — `flex: 1` + `min-width: 0; overflow: hidden;` |
