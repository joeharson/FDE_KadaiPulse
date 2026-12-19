# Phase 2 Decision Record

**ROLE: Data Scientist (FDE lens)**

Plain-language record of key modeling and feature decisions, with evidence and rejected alternatives.

---

## D1. Priority Scoring Model: Value-at-Stake Prioritiser vs Churn Predictor
- **Honest framing first:** The baseline rule's May-active **AUC is `0.308`** and **`P@5` is `0.083` (`5/60`)**, which is **below the random base rate (`0.232`)**. It is a **value-at-stake prioritiser, NOT a churn predictor**.
- **Strict leakage / tuning honesty:** In `scripts/temporal_backtest.py`, **every** method used **May-as-of (`2026-02..05` billing + May non-burst visits) features only**. Baseline weights were adjusted only on the July snapshot to stop Rs 68k dead shops from entering Thanjavur Top 5 (`D2`) and were **never tuned on Jun–Jul outcomes**.
- **Headline benchmark — May-active outlets only (`n=314`, `y_drop50`: 73 stopped or dropped `>=50%` in Jun–Jul, 23.2% base rate, total lost revenue `Rs 6.80 Cr`):** *(All-billers test below is trivial because `months_since_last_bill` alone separates already-dead shops.)*

| Method | Hits / 60 | P@5 | P@10 | AUC | Lost Rev Captured (Top 5/BDM) |
|---|---:|---:|---:|---:|---:|
| Value-only (`total_val_f`) | 6 / 60 | 0.100 | 0.108 | 0.267 | **46.5%** |
| **Baseline (`value × lapse × neglect`)** | 5 / 60 | 0.083 | 0.117 | 0.308 | **36.7%** |
| Logistic (`p_lr × value`) | 6 / 60 | 0.100 | 0.100 | 0.289 | 33.1% |
| Random top-5 (1,000 draws) | — | 0.231 | — | 0.500 | 18.8% |
| Last-month-drop-only (`-mom`) | 15 / 60 | 0.250 | 0.200 | 0.518 | 16.8% |
| Logistic (`p_lr` only) | **25 / 60** | **0.417** | **0.392** | **0.714** | 6.9% |

- **Honest comparison with `value-only`:** **`value-only` beats the baseline on lost revenue captured (`46.5%` vs `36.7%`)** and slightly on `P@5` (`0.100` vs `0.083`), because lost revenue scales directly with outlet size. Meanwhile, **Logistic (`p_lr` alone)** predicts drops far better (`25/60`, `P@5 = 0.417`, `AUC = 0.714`), **but selects tiny shops** (capturing only **6.9%** of lost revenue).
- **Choice — why Baseline still ships:**
  1. **Explainable in one counter-ready sentence** (`"dropped 74%"`, `"only 1 visit in 90 days"`, `"missed orders since Mar"`) — unlike `p_lr × value`.
  2. **Near-tied with `logistic × value`** on lost revenue captured (**36.7% vs 33.1%**) with **zero ML runtime dependencies**.
  3. **Better daily rotation than pure `value-only`:** pure `value-only` would send a BDM to the *same* 5 largest shops repeatedly, even healthy ones visited yesterday; adding `lapse_risk × neglect` surfaces slipping and under-visited high-value accounts (e.g., `OA0708` Rs 2.18 Cr with 1 visit in 90 days).
- **Secondary (trivial) test — All Feb–May billers (`n=492`, `y_drop50`: 238 positives, 48.4% base rate):** Baseline: `P@5 = 0.117`, `AUC = 0.226`, rev **27.4%**; `p_lr × value`: `P@5 = 0.250`, `AUC = 0.231`, rev **18.1%**; `p_lr` only: `P@5 = 1.000`, `AUC = 0.897`, rev **8.6%**; Decision Tree (depth 3): `P@5 = 0.933`, `AUC = 0.871`, rev **7.8%**; Lapse-only (`mslb`): `P@5 = 1.000`, `AUC = 0.819`, rev **8.8%**.
- **Cost / trade-off:** Revisit a **value-weighted** ML model only after 12+ months of clean, verified visits and orders.

---

## D2. `value_at_stake` Scaling: Actual Money vs Raw Percentile
- **Question:** How should we map `total_value_6m` to `[0, 1]` inside the baseline formula?
- **Options considered:**
  1. Raw percentile rank across all 820 outlets (`percentile_rank ** 0.55`)
  2. **70% `total_value_6m / territory_p90` (capped at 1.0) + 30% percentile rank among positive-billing outlets globally** (`0.0` if never billed)
- **Evidence:** Option 1 put **Rs 68,000** single-unit February outlets in **Thanjavur's Top 5** (`#3 OA0070`, `#4 OA0335`, `#5 OA0469`, score `42.2`) ahead of active crore-level accounts, because 40% of outlets are Rs 0 (inflating Rs 68k to ~0.37 percentile).
- **Choice:** **Option 2.**
- **Rejected alternative:** Option 1 sends BDMs after tiny dead shops.
- **Cost / trade-off:** **311** never-billed entries (after folding `OA0329`/`OA0801`) all score **`0.0`** and rank strictly below all **488** billed entries (`score 0.3–67.6`) in the **799-entry** beat list. Per BDM, billed outlets span ranks `1..33` (`BDM006`) up to `1..52` (`BDM005`), and never-billed fill the tail below them. New prospects need a separate onboarding flow if cold acquisition should be prioritized.

---

## D3. Handling the 260 Off-Territory Burst Visits in Features
- **Question:** Include or exclude the 20 × 13 exact off-territory burst visits when computing `days_since_last_visit`, `visits_nonburst_90d`, and `closed_unavail_rate_nb`?
- **Options considered:** (1) Keep raw visits in features; (2) **Exclude the 260 burst rows from recency/effort features while keeping `visits_raw_90d` and `burst_visits_excluded` as audit columns.**
- **Evidence:** 13 of the top 15 most-visited outlets (raw) were burst outlets; 17 of 20 billed Rs 0, 3 billed Rs 68k. Keeping them falsely makes neglected accounts look freshly visited by a stranger BDM.
- **Choice:** **Option 2** (260 rows excluded from features; **0 rows deleted** from `data/clean/visits_clean.csv`).

---

## D4. Features Included vs Dropped
- **Included (each answers a BDM question):** `total_value_6m`, `avg_monthly_val_active`, `territory_value_share`, `val_last_month`, `val_prev_month`, `mom_pct_change`, `trend_3m_slope`, `val_cv`, `months_billed_6m`, `months_since_last_bill`, `avg_unit_price` / `price_tier`, `days_since_last_visit` (non-burst), `visits_nonburst_90d`, `effort_vs_value_gap`, `closed_unavail_rate_nb`, `credit_days_clean`/`flag`, `tenure_months`, `type`, `neighbours_within_50m` / `paired_outlet_code`, `status_billing_mismatch`, `last_visit_date/purpose/remarks`.
- **Dropped & why:**
  - `duration_mins` — uniform noise (`49.8%` vs `49.7%` `>=20 min` on closed vs non-closed visits).
  - `check_in_is_night` / `check_in_is_round_00` — BDM log-quality signals (kept in `bdm_quality.csv`), not reasons a BDM should visit a shop.
  - `onboarded_ambiguous` — metadata flag, irrelevant to shop urgency.

---

## D5. Duplicate/Branch Pairs (GPS + Name/Phone): Fold in Ranking, Never Merge Data
- **Question:** How should duplicate/branch suspects appear in a BDM's beat and at check-in?
- **Detection rules (no merge in `data/clean/`):**
  - Rule A: Exact `0.0 m` same-owner pairs (**20** pairs)
  - Rule B: Normalised outlet name (case/spaces/`- branch` stripped) + same clean 10-digit phone matching `OA0798..OA0820` vs earlier codes (**12** pairs — **11** overlap Rule A, **1** new no-coordinate pair: **`OA0329` / `OA0801`**, `Sangeetha Digital`, Madurai, `6837618979`).
  - *Documented but not folded:* `OA0800`/`OA0407` (Salem) and `OA0814`/`OA0717` (Tirunelveli) have no coordinates and share name + owner (different phones).
- **Reconciled `location_ambiguous` totals:** **22 pairs / 44 unique outlets** (0 overlap):
  - **20** exact `0.0 m` same-owner coordinate pairs (**40** outlets)
  - **+ 1** distinct nearby `<=50 m` coordinate pair: `OA0280` / `OA0620` (Erode, `45.3 m`, **2** outlets)
  - **+ 1** no-coordinate normalised-name + phone pair: `OA0329` / `OA0801` (Madurai, `6837618979`, **2** outlets)
- **Combined billing inside folded beat entries (raw rows never merged):** The **21** folded duplicate pairs (all 20 exact `0.0 m` + `OA0329`/`OA0801`) fold into **799** beat entries. For the **4 pairs where BOTH codes have billing**, both are summed into the primary entry's beat value so **total beat value = `Rs 2,000,369,000` (Rs 200.04 Cr)** (single-code raw values preserved in `outlet_features.csv` and `outlets_clean.csv`):
  1. `OA0806` (Rs 5.82L) + `OA0007` (Rs 0.68L) — Tirunelveli → **Rs 6.50L**
  2. `OA0815` (Rs 75.41L) + `OA0234` (Rs 4.63L) — Chennai → **Rs 80.04L**
  3. `OA0471` (Rs 1.38 Cr) + `OA0810` (Rs 2.15L) — Karur → **Rs 1.40 Cr**
  4. `OA0816` (Rs 1.01 Cr) + `OA0492` (Rs 40.57L) — Vellore → **Rs 1.42 Cr**
- **Check-in rule (`D6`):** Only **199** unique owner names exist across **820** outlets (**185** repeat; **89** repeat in the same town; `Ravi Krishnan` is on **6 outlets across 4 towns**). Check-in confirmation for `location_ambiguous` uses a **2-button tap showing both outlet names (and codes)**, saved as **`"BDM-declared"`** — **NEVER owner name**.
- **GPS constants (`D7`):** `GPS_VERIFIED_RADIUS_M = 150`, `GPS_MAX_RADIUS_M = 250`, **`GPS_MAX_ACCURACY_M = 100`**.
- **Offline scope (`D8`):** **No service worker.** Offline means an already-loaded page keeps working and drafts + queued visits survive reload (`localStorage`).
