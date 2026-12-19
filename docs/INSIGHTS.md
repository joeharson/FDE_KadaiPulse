# Phase 2 Insights — Where Should This BDM Walk In Next?

**ROLE: Data Scientist (FDE lens)**

> Every number comes from `scripts/build_features_and_score.py`, `scripts/temporal_backtest.py`, and `scripts/verify_edits.py` run on `data/clean/` (as-of date `2026-07-31`; **260** off-territory burst visits excluded from recency/effort features).

---

## 1. The 178 "Quiet" Outlets Are Small — The Real Value at Stake Is 119 Active/Slipping Shops
- **Numbers:** The **200** `lapsed_2m_plus` outlets (stopped 2+ months ago) averaged just **Rs 3.3L** over 6 months (**Rs 6.58 Cr total**, **3.3%** of Rs 200.04 Cr). Meanwhile, **65** `sharp_drop` outlets (**Rs 39.94 Cr**, avg **Rs 61.5L**), **41** `mild_drop` outlets (**Rs 29.68 Cr**, avg **Rs 72.4L**), and **13** `missed_last_month` outlets (**Rs 3.05 Cr**, avg **Rs 23.5L**) represent **Rs 72.67 Cr in 6-month revenue (36.3% of total value at stake)** across just **119 outlets**. *(This Rs 72.67 Cr is total 6-month revenue of those shops — value at stake, **not** value lost.)*
- **So what for the BDM:** Focus morning energy on the **active shops slipping right now** — one saved `sharp_drop` visit is worth ~19 small lapsed tail shops.
- **So what for the manager:** Headline outlet count dropped **-38.9%** (457 → 279), which looks catastrophic, yet most of the drop is low-value tail churn. Judge field impact on **revenue retained inside the top 119 slipping accounts**, not raw visit count.

---

## 2. Field Effort Shows ~0 Correlation With Revenue
- **Numbers:** Visit count vs 6-month billing has Pearson **r = -0.0656** / Spearman **rho = -0.0190** raw across all 820 outlets, and **r = -0.0227** / **rho = +0.0315** even *after* excluding the **260** burst rows (billed 492 outlets: **r = -0.0562**, **rho = -0.0474**). Example: `OA0708` (Karur, **Rs 2.18 Cr**) got **1** visit in 90 days (49 days ago), while Rs 0 outlet `OA0717` got **21** non-burst visits.
- **So what for the BDM:** A ranked beat gives you permission to spend less time on zero-order repeat stops and protect your biggest relationships.
- **So what for the manager:** Top-20% billed-outlet coverage (`>=4` non-burst visits) varies wildly by territory — from **62.5%** (Trichy, BDM009) and **63.6%** (Vellore, BDM005) to **100%** (Madurai, Tirupur, Thanjavur, Erode, Salem).

---

## 3. Outlet Types Behave Differently — Grounding the Phase 3 Checklists

From `data/clean/outlet_type_profile.csv` (positive-billing rows only):

| Type | Outlets | Ever billed | Active Jul (all) | Lapse rate (of ever) | Units/bill (mean / med) | Weighted avg price | Entry / Mid / Prem unit mix | Avg 6m val (billed) |
|---|---:|---:|---:|---:|---:|---:|---|---:|
| **General Trade** | 444 | 61.5% | 37.4% | 39.2% | 11.1 / 5.0 | Rs 85,762 | 41.5% / 38.6% / 19.9% | Rs 41.7L |
| **Mobile Specialist** | 222 | 59.9% | 32.0% | 46.6% | 10.0 / 4.0 | Rs 87,210 | 39.0% / 40.1% / 20.9% | Rs 37.0L |
| **Premium Reseller** | 111 | 60.4% | 28.8% | **52.2%** | 11.5 / 6.0 | **Rs 91,560** | 34.7% / 36.9% / **28.4%** | Rs 41.0L |
| **Multi-Yard** | 43 | **44.2%** | **23.3%** | 47.4% | **13.0 / 9.0** | Rs 91,101 | 26.2% / **47.4%** / 26.4% | **Rs 50.5L** |

- **Numbers:** **Premium Resellers** have the highest lapse rate (**52.2%**) and highest premium mix (**28.4%** at Rs 129k). **Multi-Yard** has the lowest activation (**44.2%**) yet largest tickets (**9 median units/bill**, **Rs 50.5L** avg). **General Trade** is the volume backbone (**56.9%** of value, **41.5%** entry tier). **Mobile Specialists** have the smallest median orders (**4 units/bill**) and highest closed/unavailable rate (**15.7%**).
- **So what for the BDM:** Don't ask a Premium Reseller the same 5 questions as a General Trade shop — push flagship allocation/display norms at Premium Resellers, bulk/branch-split orders at Multi-Yard, fast-moving entry stock at General Trade, and steady replenishment/owner availability at Mobile Specialists.
- **So what for the manager:** A single generic checklist misses why Premium Resellers lapsed at **52.2%** vs General Trade at **39.2%**.

---

## 4. Even With `Probability × Value`, ML Did Not Beat the Transparent Baseline
- **Headline test — May-active outlets only (`n=314`, `y_drop50`: 73 stopped or dropped `>=50%` in Jun–Jul, base rate `23.2%`, 12-fold LOTO CV):**
  - **Baseline (`value × lapse × neglect`, May-as-of only):** `P@5 = 0.083`, `P@10 = 0.117`, `AUC = 0.308`, **lost revenue captured in Top 5 = 36.7%**
  - **Logistic Regression (`p_lr × value`):** `P@5 = 0.100`, `P@10 = 0.100`, `AUC = 0.289`, **lost revenue captured in Top 5 = 33.1%**
  - **Logistic Regression (`p_lr` only):** `P@5 = 0.417`, `P@10 = 0.392`, `AUC = 0.714`, **lost revenue captured in Top 5 = 6.9%**
- **Trivial secondary test — All Feb–May billers (`n=492`, `y_drop50`: 238 positives, base rate `48.4%`):** Included for transparency only; `months_since_last_bill` alone separates already-dead shops (`P@5 = 1.000`). Logistic (`p_lr`): `P@5 = 1.000`, rev captured **8.6%**; Logistic (`p_lr × value`): `P@5 = 0.250`, rev captured **18.1%**; Baseline: `P@5 = 0.117`, rev captured **27.4%**.
- **So what for the BDM:** You get a clear, counter-ready reason tied to real rupees at stake instead of an opaque churn score.
- **So what for the manager:** Even after giving ML the exact same value multiplier (`p_lr × value`), the baseline rule captures **more lost revenue (36.7% vs 33.1%)** with zero ML runtime dependencies. We **rejected ML**.

---

## 5. Master `Status` Contradicts Actual Billing on 1 in 3 Outlets
- **Numbers:** **274 of 820 outlets (33.4%)** have a `status_billing_mismatch` (`Active` with zero bills, or `Inactive`/`Dormant`/`Hold` that billed in July 2026). Positive-unit July billing rate is **34.4%** for `Active` vs **32.9%** for `Inactive` and **38.0%** for `Hold`.
- **So what for the BDM:** Never skip an outlet because master data says `Inactive` or `Hold` — trust the 6-month billing trend shown in the brief.
- **So what for the manager:** Master status needs a one-time cleanup fed by ERP billing, not manual typing.

---

## 6. Duration Is Unreliable Across the Whole Log — Not Just on Closed Visits
- **Numbers:** Non-blank visits marked `"shop closed"` / `"owner not available"` report `>=20 min` on **392 / 787 (49.8%)** — virtually identical to **all other visits (`2,142 / 4,306 = 49.7%`)**. We therefore **excluded duration from the Phase 2 scoring features**.
- **So what for the BDM:** The new app computes duration automatically (check-in → save) so you never have to guess or type minutes.
- **So what for the manager:** Don't coach reps solely on "long closed visits" — the entire duration column behaves like noise.

---

## 7. Duplicate/Branch Pairs (GPS + Name/Phone) Folded Without Merging — and Owner Names Repeat
- **Numbers:** **21 pairs (42 outlets)** are flagged without merging: **20 exact `0.0 m` same-owner pairs** plus **1 no-coordinate normalised-name + phone pair** (`OA0329` / `OA0801`, `Sangeetha Digital`, Madurai, phone `6837618979`). Two additional no-coordinate tail outlets share name + owner (different phones): `OA0800`/`OA0407` (Salem) and `OA0814`/`OA0717` (Tirunelveli) — noted as unconfirmed suspects, not folded.
- **Owner names are NOT unique:** Only **199 unique owner names** exist across **820 outlets** (**185** repeat; **89** repeat within the *same* town; e.g., `Ravi Krishnan` appears on **6 outlets across 4 towns**). Check-in confirmation must use **Outlet Name or Outlet Code**, never owner name.
- **Never-billed placement:** All **311** remaining never-billed entries score **`0.0`** and rank strictly at the bottom of each BDM's list (after all **488** billed entries, scores `0.3–67.6`).
- **So what for the BDM:** The beat ranking folds the 21 pairs into **799 entries** showing the code with billing history first and `"Also listed as OAxxxx"` so you don't visit the same counter twice.
- **So what for the manager:** Zero rows were deleted or merged. Finance must confirm whether these are split billing codes before anyone edits the master.
