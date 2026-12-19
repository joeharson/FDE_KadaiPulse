# Problem Framing — Tamil Nadu iPhone Distribution

**ROLE: Forward Deployed Engineer**

> Written before building application code. Every number below comes from `scripts/profile_raw.py` and `scripts/deep_dive.py` run against `data/raw/`.

---

## 1. What Was Asked vs What Is Actually Needed

- **The request as received:** A distributor wants visibility into 12 field BDMs visiting ~800 retail outlets across Tamil Nadu. Today the manager does not trust the BDM-submitted visit log, wants to know who is visited, whether the 5-step counter conversation happened, and whether time goes to outlets that matter—plus deal with shops sharing a wall where GPS alone is ambiguous.
- **The real need (through the BDM lens):** Field reps are not refusing to fill forms out of malice; they fill logs badly when logging only feeds a manager's policing sheet and gives the rep nothing back at the shop counter. At the same time, active billing outlets dropped from **457** (2026-02) to **279** (2026-07) — a **38.9% drop** — while total monthly revenue stayed roughly flat (**Rs 35.27 Cr** in Feb to **Rs 33.27 Cr** in Jul). That means the business is quietly losing its active outlet tail while leaning harder on fewer big shops.
- **What actually fixes both sides:** Give the BDM a **fast, mobile-first counter tool** that pays them *before* they type anything (who to visit first, why, owner phone, credit terms, last 6 months' billing trend, and last visit note). Capture structured outcomes in 5 quick taps on the spot—so the manager gets trustworthy visit data *as a byproduct* of a tool the BDM wants to open.

---

## 2. Who the Users Are (and What a BDM's Day Looks Like)

**Primary user — BDM (field rep):** Standing at a shop counter on a mid-range Android phone, one hand, patchy mobile data, bright sun, shopkeeper waiting.

What `data/raw/visit-log.csv` shows about a BDM's logged day (after parsing DD/MM/YYYY dates):
- **911 BDM-days** across **5,904 visits** over **3 months** (May–Jul 2026: **1,987** May, **1,960** Jun, **1,957** Jul).
- **Visits per BDM per day:** median **7**, mean **6.48** across all 5,904 visits (`6.47` when excluding the 14 blank check-in rows; `6.49` across 869 BDM-days excluding the 260 off-territory burst rows), min **1**, max **26** (`25` excl. bursts).
- **Working hours:** main cluster is **10:00–17:59** (`10h`: 1,176, `11h`: 1,118, `12h`: 1,004, `13h`: 895, `14h`: 702, `15h`: 520, `16h`: 278, `17h`: 160), with **31** logged night visits (`01:xx–03:xx`: 26, `23:xx`: 5) and **6** at `18:xx`.
- **Span between first and last check-in** (days with >=2 visits): median **4.57 hours**, mean **4.55 hours**, max **15.30 hours**.
- **Towns per day:** **238** of 911 BDM-days (**26.1%**) show visits in >1 town — driven largely by **286 off-territory visits** (260 of which are 20 exact 13-visit bursts to zero/near-zero billing outlets).
- **Logged visit duration** (5,093 non-blank rows; **811 blank, 13.7%**): min **5 min**, median **15 min**, mean **19.34 min**, max **45 min**.

**Secondary user — Sales Manager:** Needs to trust that field time is going to revenue-at-risk shops, that conversations happened (not gate-shots marked "shop closed" with 30-min durations), and that duplicate/ambiguous locations aren't being conflated.

---

## 3. What the Manager Needs to Trust — Honest Feasibility Check

| Manager question | Can this data honestly establish it? | Evidence / gap |
|---|---|---|
| Which outlets drive revenue and are slipping? | **Yes** (for 6 months) | `billing-monthly.csv` has 2,142 rows (2026-02..07), 0 orphan codes, 5 clean unit price tiers (`Rs 62k–129k`). Limitation: only 6 months, no weekly/order-level data. |
| Whether the BDM went to the right shop (location)? | **Partially — must flag ambiguity** | **108 outlets (13.2%)** have no coordinates -> `unverifiable`. **21 pairs (42 outlets)** are within 50 m (20 pairs are **0.0 m** exact duplicates/branches!) -> `location ambiguous`, requiring owner/conversation confirmation. |
| Whether a real counter conversation happened? | **No — not from historical data** | Remarks like `"shop closed"` (474 rows) have durations >=20 min on **183** rows (>=30 min on **93**). `"owner not available"` (436 rows) has >=20 min on **209** rows (>=30 min on **96**). Historical logs cannot be verified retroactively. |
| Whether the right amount was collected vs owed? | **No — impossible with current data** | **There is no receivables / invoice-aging / payment dataset.** We can show Credit Days (once cleaned) and record what the BDM collects going forward, never fake an "amount owed". |
| Which BDM officially owns each outlet? | **Inferred — must document conflicts** | No assignment column exists. After town normalisation, territory matches the modal visiting BDM for **799 of 819 visited outlets** (**1** outlet, `OA0807`, has 0 visits), leaving **20** conflicts where an out-of-territory BDM logged **exactly 13 visits**. |
| Whether a visit was fabricated by timestamp? | **Flagged as risk, not proof** | `:00` exact check-in times reach **14.3%** for BDM007 (random expected: 1.7%). **212** visits fall on Sunday (**64** on unambiguous ISO dates). **31** fall at night (`01–03`, `23`). Flags guide coaching, not automatic accusations. |

---

## 4. Three Candidate "One Flows"

| Option | What it does | For BDM? | Verdict |
|---|---|---|---|
| A. Manager Visit-Audit Dashboard | Ranks suspicious BDMs, flags ghost visits, shows value concentration charts | **No** — pure surveillance; BDMs will keep typing rubbish | **Rejected** — violates BDM-first rule |
| B. Weekly Beat & Route Optimiser | Auto-generates a Mon–Sat route map grouping nearby shops | Somewhat — helps driving, not the counter conversation | **Rejected** — 108 shops lack GPS; doesn't fix untrusted conversation logs or the 38.9% active-outlet drop |
| **C. "The Counter Conversation" (mobile-first beat + brief + 5-item checklist)** | Shows ranked today's beat -> 10-second outlet brief -> type-specific max-5-item checklist -> honest GPS check-in -> saves computed duration locally/SQLite | **Yes** — immediate value before typing, minimal tapping, honest when GPS/data fails | **CHOSEN** — directly addresses the company's follow-up ("help the field rep most") and turns visit logging into a trustworthy byproduct |

**What we deliberately leave out (for now):**
- Manager dashboard / analytics UI (data saved in SQLite is query-ready for Phase 2 later)
- User authentication / passwords (simple BDM picker; noted openly in README)
- ML churn model if it fails to beat a transparent weighted rule (evaluated in Phase 2)
- Receivables / "amount owed" calculation (data does not exist)
- Master-data merging of duplicate `0.0 m` outlets (business must confirm if they are separate billing accounts or accidental duplicates)

---

## 5. Three Measurable Success Signals for a Real Pilot

If we pilot with **2–3 BDMs for 2 weeks**, we would measure:
1. **Unprompted adoption & completion:** `>= 80%` of billed/target outlets on each pilot BDM's weekly beat logged through the app *in real time* (check-in timestamp during shop hours, duration computed by app start-to-save rather than blank/typed), vs baseline **13.7%** blank durations and **223** extra same-day duplicate rows.
2. **Data trustworthiness delta:** Share of `"shop closed"` / `"owner not available"` visits reporting >=20 min duration drops from the historical baseline (**392 / 787 = 49.8%** of non-blank closed/unavailable visits) to **`< 5%`**, and exact `:00` check-in spikes drop toward natural randomness (`~2%`).
3. **Actionable follow-through on slipping value:** `>= 60%` of top-priority (slipping/high-value) visits record a concrete next action (reason pick-list + help committed or order units) — measured against the **38.3%** blank remarks and **9.0%** blank purposes today — plus pilot BDMs confirming in a 10-minute debrief that the brief saved them time at the counter.

---

## 6. Open Questions (Data Cannot Answer — Max 5) & Working Assumptions

| # | Question the data cannot answer | Assumption we will use |
|---|---|---|
| 1 | Are the **20 exact `0.0 m` duplicate pairs** (e.g., `OA0169` / `OA0812` "Meenakshi Traders - Branch") separate billing entities, sister counters, or accidental master-data duplicates? | **Do not merge or delete.** Keep both rows, flag `same_location_pair`, warn the BDM on check-in, and require owner/conversation confirmation. |
| 2 | Why are **260** visits logged by out-of-territory BDMs in **exact bursts of 13** to zero/near-zero-billing outlets? Were those real temporary handovers or log pollution? | Assign primary ownership by **normalised Town -> BDM Territory**; keep all raw visits and flag `is_off_territory` + `is_off_territory_burst` so scores never blindly reward ghost visits. |
| 3 | Is there a hidden **receivables / overdue balance** ledger outside these 4 CSVs? | Assume **no**; never compute or display "amount owed". Show Credit Days (with `BLANK` displayed honestly as "Not recorded") and capture "amount collected today". |
| 4 | For the **108 outlets** with blank Credit Days, should they default to COD (`0`) or standard `30` days? | **Do not impute.** Store `credit_days = NULL`, flag `credit_days_missing`, and display `"Not recorded — confirm with owner"` in the app. |
| 5 | Does the company want **Status** (`Active`/`Dormant`/`Hold`/`Inactive`) to gate who a BDM visits? | **No** — historical billing shows Status is completely decoupled from actual positive-unit July billing (e.g., **32.9%** of `Inactive` outlets billed in July vs **34.4%** of `Active`). Drive priority from **billing + visit facts**, and surface Status mismatches as a data-hygiene note. |
