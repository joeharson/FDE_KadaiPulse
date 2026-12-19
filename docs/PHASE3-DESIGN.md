# Phase 3 Design — "The Counter Conversation"

**ROLE: Product Engineer (FDE lens)**

> Design only — no application code yet. Every number comes from scripts run on `data/clean/`. Built for a BDM standing at a shop counter on a mid-range Android phone, one hand, bright sun, patchy mobile data, shopkeeper waiting.

**Stack:** Python 3.12 + FastAPI + SQLite + static mobile-first HTML/CSS/JS (zero build step, zero npm, minimal dependencies: `fastapi`, `uvicorn`, `pytest`, `httpx`).  
**As-of date:** Configurable (`AS_OF_DATE`, default `2026-07-31`, latest billing month `2026-07`), always shown as a small badge in the header.

---

## 1. The First 10 Seconds (Value Before Typing Anything)

1. Tap your name once (`no password`, remembered in `localStorage` so tomorrow opens straight to your beat).
2. Immediately see **Today's Top 7 Stops** — **7** comes directly from the data (**median 7 visits per BDM-day** across 911 BDM-days, mean 6.48; 869 non-burst days also median 7, mean 6.49) — ranked by Phase 2 baseline score (`value × lapse × neglect`).
3. Each card shows **before a single tap**: Outlet Name (or `(Unnamed OA0277)`), Type badge, Score bucket tag (`Sharp drop`, `Missed month`, `Low coverage`, etc.), **one plain-language counter sentence** you can say out loud, and an `"Also listed as OAxxxx"` amber pill when paired (21 folded pairs → **799** total beat entries across 820 records).
4. A single `"Show all N outlets"` toggle reveals the rest of the territory (billed ranks first, **311** never-billed entries at score `0.0` at the bottom).

---

## 2. Screens (360px Mobile-First, Single Column)

| # | Screen | Purpose | Key Elements & Tap Targets (`>=48px` height) |
|---|---|---|---|
| **S1** | **Pick BDM** | Zero-friction entry (no auth; noted openly in README) | 12 large territory cards (`BDM001 Sundar R · Chennai`, etc.), last-used card pinned at top, as-of date pill (`Data as of 2026-07-31`), offline-queue banner if unsent visits exist. |
| **S2** | **Today's Beat (Top 7)** | Show who to visit next and why | Ranked Top 7 cards (score badge, name, type, distance-neutral priority tag, 1-line `counter_reason`, duplicate note pill if paired, `Done today` green check once saved). Subtle search box + `"Show all N"` button + `"Refresh"` + pending offline sync pill. |
| **S3** | **Outlet Brief** | 10-second counter prep before walking in | Outlet Name + Code (`(Unnamed OA0277)` fallback); **Owner name** (display only, never used for ID verification); **Tap-to-call button** (`tel:`) — disabled honestly with `"No valid phone (raw: 0)"` for the **89** outlets missing/zero phone; **Credit terms pill** (`COD / 0 days`, `15 / 30 / 45 days`, or `"Not recorded — confirm with owner"` for **108** blank rows — **never "amount owed"**); **This vs Last month** hero comparison + **6-month billing bar sparkline** (SVG, zero chart lib); **Last non-burst visit card** (date, purpose, remark, `"owner not available"` / `"shop closed"` badge; if `visit_date_ambiguous=1`, shows `"date ambiguous (DD/MM assumed)"`); **Status mismatch note** if applicable (274 outlets); optional `"Also listed as OAxxxx"` card showing partner code's 6-mo value. Sticky bottom CTA: **`Start Check-In`** (starts the real session timer immediately!). |
| **S4** | **Check-In + 5-Item Type Checklist** | Honest location check + fast one-hand counter capture | **Top card — GPS Check-In:** live status chip (`verified` / `location_ambiguous` / `unverifiable`) with exact distance in metres, GPS accuracy, **explicit manual confirmation by Outlet Name or Outlet Code** when flagged as ambiguous/duplicate (never owner name!). **Quick-exit toggle:** `"Shop closed / Owner not available"` skips order items, logs concise outcome, and still records true elapsed time. **Checklist:** **exact 5 items** tailored to the outlet's `Type` (see §3 below). Sticky bottom CTA: **`Save Visit`** (`computed duration = saved_at - started_at`, never typed!). |
| **S5** | **Saved & Next Stop** | Reward + momentum | Confirmation card showing saved `visit_id`, computed duration (`e.g. 6m 14s`), check-in status badge, sync status (`Saved to server` vs `Saved offline — will sync`), summary of what was captured, and huge primary CTA: **`Open Next Stop (#2: ...)`** plus secondary `"Back to Beat"`. |

**Field-condition design choices:**
- **Bright sun:** High-contrast `#0F172A` text on `#FFFFFF` / `#F8FAFC` surfaces, bold status badges (green `#15803D`, amber `#B45309`, slate `#475569`, red `#B91C1C`), no low-contrast grey-on-grey.
- **One hand / mid-range Android:** Sticky bottom action bar (`56px`), `>=48px` tap targets, pick-list chips before keyboard typing, `inputmode="numeric"` for rupee/unit inputs, zero heavy JS frameworks.
- **Long names:** Tested up to and beyond actual dataset max (**outlet name max 30 chars**, **owner name max 18 chars**), wrapping gracefully without clipping CTAs.

---

## 3. Exact 5-Item Checklists by Outlet Type (Grounded in `outlet_type_profile.csv`)

Every checklist keeps the 5-step counter conversation (**performance → blocker → support committed → collection → next order**), NEVER exceeds **5 items**, and adapts wording/defaults to what the Phase 2 data proved for each type:

### A. General Trade (`n=444`, 56.9% of value, 41.5% entry tier, 39.2% lapse, med 5 units/bill)
1. **Performance & blocker check (pick-list + optional short note):** *Why did orders move/stall this month?* — Chips: `Entry stock moving slow` · `Margin / competitor price` · `Cash flow tight` · `Waiting on scheme` · `All good` + optional 1-line note.
2. **Entry-model stock check (pick-list):** *Fast-moving entry iPhones (Rs 62k–68k) on counter?* — `Stocked` · `Low (1–2 units)` · `Out of stock` · `Not checked`.
3. **Help committed (pick-list + optional note):** `Send scheme sheet` · `Check price match` · `Follow up on credit` · `Arrange faster delivery` · `None needed`.
4. **Collection received today (optional numeric Rs, `inputmode="numeric"`):** Label shows **credit terms** (`e.g. "Credit: 30 days — no overdue ledger loaded"`). Captures `collected_amount_rs` (never fabricates "amount owed").
5. **Next order commitment (numeric units + quick `+1 / +3 / +5` chips + tier pick-list):** `next_order_units` (default hint: `typ. 5 units`) + tier (`Entry 62–68k` / `Mid 79–94k` / `Premium 129k` / `No order today`).

### B. Mobile Specialist (`n=222`, med 4 units/bill, 46.6% lapse, highest closed/unavail 15.7%)
1. **Decision-maker & blocker check (pick-list + note):** `Price / margin gap` · `Finance / EMI tie-up issue` · `Walk-in demand slow` · `Model out of stock` · `Owner busy / partial chat` · `All good`.
2. **Repeat-replenishment rhythm (pick-list):** *Best cadence for this counter?* — `Weekly small order` · `Fortnightly` · `Monthly` · `Pause for now`.
3. **Help committed (pick-list + note):** `Share EMI / scheme poster` · `Flag mid-tier allocation` · `Escalate complaint` · `Book owner callback time` · `None needed`.
4. **Collection received today (numeric Rs):** Displays credit terms (`Not recorded` if blank, e.g. `OA0662`). Never fabricates "amount owed".
5. **Next order commitment (numeric units + `+1 / +2 / +4` chips + tier):** Hint `typ. 4 units` (40.1% mid / 39.0% entry).

### C. Premium Reseller (`n=111`, highest lapse **52.2%**, highest avg price **Rs 91,560**, **28.4%** premium tier)
1. **Flagship drop / blocker check (pick-list + note):** `Flagship (129k) stock gap` · `Display / demo issue` · `Margin vs online / LFR` · `High-value demand dip` · `All good`.
2. **Display & demo readiness (pick-list):** *Directly addresses `"display not as per norms"` remarks + flagship mix* — `Display compliant` · `Needs demo / POS refresh` · `Stock hidden / boxed` · `Not checked`.
3. **Help committed (pick-list + note):** `Request flagship allocation` · `Send demo/POS kit` · `Escalate margin query` · `Joint promo plan` · `None needed`.
4. **Collection received today (numeric Rs):** Shows credit terms cleanly, zero fabricated balance.
5. **Next order commitment (numeric units + `+2 / +5 / +10` chips + tier):** Hint `typ. 6 units`, pre-highlight `Premium (129k)` / `Mid (79–94k)`.

### D. Multi-Yard (`n=43`, lowest activation **44.2%**, largest ticket **med 9 units/bill**, **Rs 50.5L** avg 6-mo value, **47.4%** mid tier)
1. **Account / branch blocker check (pick-list + note):** `Consolidating under another code` · `Credit limit bottleneck` · `Mid-tier supply delay` · `Price negotiation pending` · `All good`.
2. **Which code is ordering? (pick-list / confirmation):** *Addresses multi-branch & duplicate codes* — `Confirm OAxxxx active` · `Orders split across branches` · `Ask Finance to review code` · `N/A`.
3. **Help committed (pick-list + note):** `Review bulk slab / credit terms` · `Align central buyer call` · `Confirm branch delivery split` · `None needed`.
4. **Collection received today (numeric Rs):** Shows credit terms cleanly, zero fabricated balance.
5. **Next order commitment (numeric units + `+5 / +10 / +20` chips + tier):** Hint `typ. 9 units`, pre-highlight `Mid (79–94k)`.

*(Shortcut if `"Shop closed / Owner not available"` is tapped: stores `outcome_status = shop_closed | owner_unavailable`, skips items 2–5, keeps optional callback note, computes real elapsed duration.)*

---

## 4. Check-In Status Rules (Exact — Never Fake a Pass)

GPS coordinates in `outlets_clean.csv` are never edited or guessed. At check-in, the app requests browser geolocation (`enableHighAccuracy: true, timeout: 8000`) and evaluates **in strict order**:

| Status | Exact Rule | UI Behaviour & Saved Proof |
|---|---|---|
| **`location_ambiguous`** | Outlet **has** a flagged duplicate/branch pair (`is_same_owner_0m_pair = 1` OR `duplicate_pair_rule != ''`, **21 pairs / 42 outlets** — including no-GPS `OA0329`/`OA0801`) **OR** has another outlet within **50 m** (`OA0280`/`OA0620`, Erode `45.3 m`), **OR** user's GPS is within `<=150 m` of *both* the outlet and a neighbour | **Never auto-pass.** Show amber banner: *"GPS cannot tell which listing you're at (`OA0812` vs `OA0169`). Confirm **Outlet Name or Outlet Code** below."* User picks/types **Outlet Name or Code** (**NEVER owner name** — only 199 unique owners exist across 820 outlets!). Stores `confirmed_outlet_ref`, `distance_m` (or `NULL` if no coords), `gps_accuracy_m`, `checkin_status = "location_ambiguous"`. |
| **`unverifiable`** | Outlet has **no coordinates** (`108` outlets, excluding `OA0329`/`OA0801` which stay `location_ambiguous` due to duplicate rule) **OR** browser GPS denied / unavailable / timed out **OR** GPS accuracy `> 200 m` **OR** user is `> 250 m` away from the outlet pin (with reason chip: `GPS drift` / `Outside meeting` / `Pin looks wrong`) | **Honest flag, never blocked!** Show slate/red banner explaining *why* (`"No GPS pin on file"`, `"GPS permission denied"`, or `"You are 640 m from the pin"`). Optional `location_note` chip. Saves `checkin_status = "unverifiable"` + `checkin_reason`. |
| **`verified`** | Outlet has valid coordinates, is **NOT** in any duplicate/branch pair or `<=50 m` neighbour set, GPS succeeded with `accuracy <= 200 m`, **AND** Haversine distance to the outlet pin is **`<= 150 m`** | Show green badge: `"Verified · 34 m from outlet pin (±18 m)"`. Saves `checkin_status = "verified"`, `distance_m`, `gps_accuracy_m`. |

> **Why `confirmed_outlet_ref` (Outlet Name or Code) and NOT owner name:** `scripts/verify_phase2_fixes.py` proved **185 of 199** owner names repeat (**89** inside the same town; `Ravi Krishnan` is on **6 outlets across 4 towns**). Asking a BDM to confirm `"Ravi Krishnan"` would verify nothing. Confirming `"OA0329 — Sangeetha Digital"` (or picking between `OA0812 Meenakshi Traders - Branch` vs `OA0169 Meenakshi Traders`) forces explicit account identity.

---

## 5. SQLite Schema (`data/app.db`, seeded cleanly from `data/clean/`)

| Table | Purpose | Key Columns |
|---|---|---|
| `meta` | App config | `key PK`, `value` (`as_of_date`, `seeded_at`, `data_version`) |
| `bdms` | 12 reps | `bdm_code PK`, `bdm_name`, `territory`, `phone_clean`, `phone_flag` |
| `outlets` | All **820** outlets (zero dropped/merged) | `outlet_code PK`, `outlet_name`, `outlet_name_missing`, `type`, `town`, `assigned_bdm_code`, `owner_name`, `phone_clean`, `phone_flag`, `phone_raw`, `credit_days_clean`, `credit_days_flag`, `latitude`, `longitude`, `coords_flag`, `status_clean`, `status_billing_mismatch`, `neighbours_within_50m`, `neighbour_codes_50m`, `paired_outlet_code`, `duplicate_pair_rule`, `pair_display_note`, `is_hidden_pair_secondary`, `priority_score`, `score_bucket`, `counter_reason`, `total_value_6m`, `val_last_month`, `val_prev_month`, `mom_pct_change`, `months_billed_6m`, `months_since_last_bill`, `avg_unit_price`, `days_since_last_visit`, `visits_nonburst_90d`, `last_visit_date`, `last_visit_purpose`, `last_visit_remarks`, `last_visit_ambiguous` |
| `billing_monthly` | 2,142 monthly rows (sparkline) | `outlet_code`, `month`, `units`, `value`, `is_zero_billing`, `PRIMARY KEY (outlet_code, month)` |
| `historical_visits` | 5,904 legacy rows (audit / reference) | `visit_id PK`, `bdm_code`, `outlet_code`, `visit_date_clean`, `visit_date_ambiguous`, `duration_mins_clean`, `duration_missing`, `purpose_clean`, `remarks_clean`, `is_closed_or_unavailable`, `is_off_territory_burst`, `is_dup_bdm_outlet_date` |
| `new_visits` | **App-captured visits** (trustworthy source going forward!) | `client_visit_id PK` (UUID for idempotent offline retry!), `bdm_code`, `outlet_code`, `outlet_type`, `started_at`, `saved_at`, `duration_seconds` *(computed, never typed!)*, `outcome_status` (`completed` / `shop_closed` / `owner_unavailable`), `checkin_status` (`verified` / `location_ambiguous` / `unverifiable`), `checkin_reason`, `distance_m`, `gps_accuracy_m`, `user_lat`, `user_lng`, `confirmed_outlet_ref`, `checklist_json` (exact 5 answers), `collected_amount_rs` *(nullable)*, `next_order_units` *(nullable)*, `next_order_tier`, `saved_offline` (`0/1`), `created_at`, `as_of_date_context` |

> **Idempotency for patchy networks:** `client_visit_id` (UUID generated when tapping `Start Check-In`) is the primary key of `new_visits`. Retrying a timed-out POST returns the existing record with HTTP `200` instead of creating duplicate same-day rows (preventing the 223 extra duplicate rows we found in legacy data!).

---

## 6. FastAPI Endpoints (Minimal, Clean JSON)

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/health` | Status, `as_of_date`, row counts (`outlets=820`, `ranking=799`, `new_visits=N`). |
| `GET` | `/api/bdms` | List 12 BDMs + today's beat count & completed-today count. |
| `GET` | `/api/bdms/{bdm_code}/beat?limit=7&include_all=false&q=` | Ranked outlets for BDM (excludes `is_hidden_pair_secondary=1` → 799 total; default `limit=7`; includes `done_today` flag & `pair_display_note`). |
| `GET` | `/api/outlets/{outlet_code}/brief` | Full Outlet Brief: master info, 6-mo billing array, paired outlet summary (if any), nearby `<=50 m` outlets list, last non-burst visit, checklist schema for this outlet's `type`, and today's saved visits if any. |
| `POST` | `/api/visits` | Save a completed (or closed/unavailable) visit. Server **recomputes** `duration_seconds` from `started_at`/`saved_at`, **re-evaluates** `checkin_status` server-side from submitted `user_lat`/`user_lng` + `accuracy` + `confirmed_outlet_ref` (never blindly trusting client status!), enforces max-5-item checklist validation & `client_visit_id` idempotency. |
| `GET` | `/api/bdms/{bdm_code}/visits/today` | Today's saved visits for momentum & duplicate check. |

---

## 7. Offline Storage & Sync Plan (`localStorage`)

Real Tamil Nadu field connectivity drops mid-visit. Everything critical works without waiting for the network:

1. **Cached beat & briefs:** `beat_cache:{bdm_code}` + `brief_cache:{outlet_code}` updated whenever online, so opening the next outlet in a dead basement still renders immediately.
2. **Active checklist draft:** `draft:{bdm_code}:{outlet_code}` auto-saved on every tap (`started_at`, GPS reading, selected chips, notes, numeric inputs). Reloading the tab or switching apps never loses progress.
3. **Offline submit outbox:** `outbox_visits` (array of queued visit payloads, each with its `client_visit_id`). If `POST /api/visits` fails or `navigator.onLine === false`, the visit is appended to `outbox_visits`, marked `"Saved offline — will sync"`, and the BDM can **keep moving to the next shop**. Auto-flushes on `window.online` event, app launch, and manual `"Sync now"` tap.

---

## 8. How Saved Data Gives the Manager a Trustworthy View Later (Zero Extra BDM Effort)

Every field in `new_visits` is ready for SQL queries the manager can trust immediately — without asking BDMs to fill a second form:
- **Real duration** (`duration_seconds` computed from `started_at → saved_at`) kills the uniform 5–45 min noise.
- **Honest GPS audit trail** (`verified` vs `location_ambiguous` + `confirmed_outlet_ref` vs `unverifiable` + reason) separates true check-ins from blind pin-misses.
- **Actionable structured outcomes** (`checklist_json`, `collected_amount_rs`, `next_order_units`) track *why* active shops are slipping instead of 38.3% blank remarks.
- **Zero accidental duplicates** (`client_visit_id` idempotency).
- ** Pilot signal measurement:** All 3 Phase A success signals can be computed straight out of `new_visits` in one SQL query!

---

## 9. Explicitly Left Out (and Why)

| Left out | Why | Cost of leaving it out |
|---|---|---|
| **Manager dashboard / analytics UI** | Brief & follow-up say build for the **BDM first**; surveillance screens hurt adoption. Data in SQLite is ready for a dashboard later. | Manager checks SQL/CSV export during the 2-week pilot. |
| **Auth / passwords / SSO** | Slows down demo & counter access; 12 fixed BDMs on a single pilot. Noted clearly in README. | Anyone with URL can pick any BDM (must add auth before production rollout). |
| **Visit-quality scoring page** | Same reason as dashboard — secondary to getting clean visits captured first. | No automated anomaly leaderboard in v1. |
| **ML churn model** | Rejected in Phase 2 (`D1`): baseline captures **36.7%** vs **33.1%** (`p_lr × value`) and **6.9%** (`p_lr` only) of lost revenue on May-active outlets. | Must revisit after 12+ months of clean logs. |
| **Receivables / "amount owed"** | Data does not exist. Showing a guessed balance would destroy BDM & owner trust. | Rep confirms pending balance verbally and logs `collected_amount_rs`. |
| **Master-data merging of duplicate codes** | 10 of 20 `0.0 m` tail codes carry active billing (up to Rs 1.64 Cr). Only Finance can decide if they are split accounts. | Secondary codes remain in `outlets` table and `data/clean/`. |

---

## 10. Test Plan (for Phase 4 + Phase 5 QA)

- **Unit tests (`pytest`):** scoring, name+phone duplicate rule, Haversine distance, server-side check-in classifier (`verified` / `location_ambiguous` / `unverifiable` for every branch: duplicate pair, no-coord duplicate, `45.3 m` Erode neighbour, GPS denied, accuracy >200 m, >250 m away), checklist max-5 validation, idempotent `client_visit_id` save.
- **API tests (`httpx` / FastAPI `TestClient`):** health, beat length (`7` default, `include_all`), brief with `OA0662` (`V00002` row), unnamed `OA0277`, duplicate `OA0812` & `OA0329`, POST visit & duplicate retry returns 200 without doubling rows.
- **Mobile browser QA (360×800 viewport with screenshots):**
  1. **`V00002` / `OA0662`** (`BDM006`, `Thanjavur` from `Tanjore`, missing credit days, `"owner not available"`, blank legacy duration, active 6-mo biller)
  2. **No-coord outlet** (`unverifiable` honest banner — e.g. `OA0005` or `OA0378`)
  3. **Shared-pin duplicate pair** (`OA0812` / `OA0169`, Madurai — `location_ambiguous`, confirm by Outlet Name/Code, NOT owner name)
  4. **No-coord name+phone duplicate** (`OA0329` / `OA0801`, Madurai — folded in beat, primary `OA0329` shown, `location_ambiguous`!)
  5. **Unnamed outlet** (`OA0277`, Karur `#1` — displays `(Unnamed OA0277)` cleanly)
  6. **Duplicate visit retry** (same `client_visit_id` submitted twice → 1 SQLite row)
  7. **GPS denied** → honest `unverifiable`, still saves
  8. **Offline mid-visit** → draft survives reload + queued in `outbox_visits` + syncs cleanly on reconnect
  9. **Long names stress test** (injected 60-char outlet/owner strings verify no 360px overflow)
  10. **Smallest beat BDM (`BDM006`: 51 entries)**
- **Clean-machine run:** fresh clone + fresh venv + one command (`python run.py`), timed and recorded.

---

## 11. Open Questions (Max 5 — Only Where Data Cannot Answer)

1. Should `"Shop closed / Owner not available"` visits count toward the BDM's **7-stop daily beat** completion, or push another stop in? *(Default assumption: mark attempted in amber and keep the option to open the next stop.)*
2. Should the **89** outlets with missing/placeholder-`0` phone numbers show a quick `"Save owner phone"` field during the visit? *(Default assumption: no in v1 — keep checklist strictly <=5 items and show `"No valid phone"` honestly.)*
3. On `location_ambiguous` check-in (`<=50 m` or duplicate rule), is **picking from a 2-button radio list** (`OA0812` vs `OA0169`) acceptable, or do you want the BDM to **type the last 4 digits of the Outlet Code**? *(Default assumption: 2-button tap for one-hand speed, with typed-code fallback noted as stricter option.)*
4. Should the default check-in radius stay **`150 m` verified / `250 m` max** (accounting for mid-range Android urban GPS drift in Tamil Nadu markets)? *(Default assumption: `150 m` verified, `>250 m` flagged `unverifiable` with reason chip.)*
5. Confirm `AS_OF_DATE = 2026-07-31` as the default seeded view in `run.py` (with CLI flag / env var to override). *(Default assumption: yes.)*
