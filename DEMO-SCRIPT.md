# 5-Minute Video Demo Script

**ROLE: Technical Writer (FDE handoff)**

> Target length: **~5:00**. Every number, row, screen, and click matches the real app and logs.  
> **Setup before recording:** Run `python run.py`, open Chrome at `http://127.0.0.1:8000`, toggle DevTools (`F12`) device toolbar to **`360×640`** for Segment 1 (and switch to tablet width **`768×1024`** or **`1024×768`** for Segment 2c to show the two-pane layout), and open **More tools → Sensors** so you can set Madurai GPS (`9.886453, 78.094188`).

---

## Segment 1 — Problem & Why This Flow (`0:00 – 0:30`, 30s)

- **Screen:** `S1 Pick BDM` (`01_bdm_picker.png` view — `http://127.0.0.1:8000`).
- **Clicks:** None yet — hold on the 12-territory picker showing `As of 2026-07-31`.
- **Say:**
  > "This distributor has 820 iPhone retail outlets across Tamil Nadu and 12 field BDMs. Between February and July 2026, active billing outlets dropped 39% — from 457 to 279 — while revenue stayed around Rs 31 to 36 crore a month. Managers don't trust the visit log, and reps fill it in badly when it only feels like policing. So instead of building a manager dashboard, I built **The Counter Conversation** — a 360px phone tool that helps the rep *before* they type anything, so trustworthy visit data falls out naturally."

---

## Segment 2 — One Real Row End-to-End: `OA0812` "Meenakshi Traders - Branch" (`0:30 – 2:30`, ~2 min)

### 2a. Raw row → cleaned row (`0:30 – 1:05`)
- **Screen:** Split or quick flash of `data/raw/outlets.csv` lines for `OA0169` & `OA0812`, then `data/clean/outlets_clean.csv` (or briefly show both records).
- **Key facts to show/say:**
  > "Let's follow one real row: **`OA0812`, Meenakshi Traders - Branch** in Madurai.
  > - Raw: `MADURAI`, phone `+91 63779 91158`, onboarded `21/08/2020`, `15` credit days, **blank Status**, pin `9.886453, 78.094188`.
  > - Cleaned (raw kept untouched alongside): `Madurai`, `6377991158`, `2020-08-21`, `assigned_bdm_code = BDM002`.
  > - Now look at its twin **`OA0169`, Meenakshi Traders**: **exact same** owner (`Arun Babu`), phone, onboarded date, and **exact same GPS pin — `0.0 m` apart**.
  > - Billing tells the story: **`OA0812` billed Rs 1.64 Cr across all 6 months** (`Rs 45.12L` in July alone), while **`OA0169` billed Rs 0** — yet **`OA0169` got 13 off-territory visits from `BDM008` in Coimbatore**, part of the 260 burst rows we excluded from effort features. We did **not** merge or delete either row."

### 2b. Score & counter reason in the Beat (`1:05 – 1:35`)
- **Screen:** App at `http://127.0.0.1:8000`.
- **Clicks:**
  1. Point at the **`Start here`** card on `/` and tap **`Prakash M · BDM002 · Madurai`**.
  2. Point briefly at the default **Top 7** stops (median 7 visits/day in old log (not verified)) plus **`Follow-ups due`** if any prior promises were marked `Partly` or `Not yet`.
  3. Type **`OA0812`** into the search box (`Search name, code, or type`) — *or tap **`Show all 64 outlets`** and scroll down (`OA0812` is rank **`#13`**, outside the default Top 7)*.
- **Point to on screen:**
  - `#13 · Meenakshi Traders - Branch`, score **`8.8`**, pill `Steady`, `Mobile Specialist`.
  - Reason line: *"Steady partner (Rs 45.1L in 2026-07, avg Rs 27.4L/mo) — confirm stock levels and next order."*
  - Amber pair note: **`Also listed as OA0169 (Meenakshi Traders, Rs 0 6-mo)`**.
- **Say:**
  > "Notice the beat folds both listings into **one** card showing the code with billing history — `OA0812` — while keeping both records intact underneath. And we didn't filter it out for blank Status."

### 2c. Tablet Two-Pane Brief → Check-In → `BDM-declared` → Promise Carried Forward (`1:35 – 2:30`)
- **Viewport:** Switch DevTools to tablet width **`768×1024`** (or landscape **`1024×768`**) so the Beat stays on the left and the Outlet Brief / Check-In opens on the right.
- **Clicks:**
  1. Tap the **`OA0812`** card → **Outlet Brief** opens in the right pane (bottom sheet on phone). Point to the **Talk track (`Say / Ask / Offer`)** card, expand **`Why this rank?`** (`0.980 × 0.280 × 0.320 = 8.8`), and scroll briefly to the **inline SVG Neighbour mini-map** (`OA0169: 0.0 m (same pin)` cleanly separated from `OA0812 (this outlet)` — no map library, no continuous GPS tracking). Point to: owner (`Arun Babu`, display only), tap-to-call `6377991158`, credit terms `15 credit days` (**no fake "amount owed"** because there is no receivables data), 6-month bar chart (`7→30→28→47→35→48` units), and the duplicate warning banner.
  2. In DevTools → Sensors, make sure Location is set to `9.886453, 78.094188` (`0 m` from the pin!).
  3. Tap **`Start Check-In`**. Notice the **`Draft saved`** indicator next to the live timer.
  4. Point at the amber banner: **`Check-in: Location ambiguous`** — *"Shares pin or sits within 50 m of another listing."* Even standing **0 m** on the pin, GPS **cannot** prove which listing you're in, so it refuses to fake a green pass.
  5. Point out the 2 buttons use **outlet name and code** (`Meenakshi Traders - Branch (OA0812)` vs `Meenakshi Traders (OA0169)`), **not** owner name — because only **199** unique owner names exist across **820** outlets (`Ravi Krishnan` is on 6 outlets in 4 towns).
  6. Tap **`Meenakshi Traders - Branch (OA0812)`**, answer item 1 (`All good`), pick a concrete item 3 promise (e.g. `Share EMI / scheme poster` + note `WhatsApp PDF`), enter item 5 (`5 units`), then tap **`Save Visit`**.
  7. Show **Visit Saved** (toast + vibration where supported): **`Saved under record: OA0812`**, **`Confirmed at counter: OA0812 — Meenakshi Traders - Branch (BDM-declared)`**, `Check-in: location_ambiguous`, **computed duration** (never typed), local **`Send WhatsApp Recap`** (`wa.me` button — valid phone only, no data sent by the app), **`Nearby next`** unvisited outlets within `1,500 m` (stored coordinates only), and the live-updating **Day Tally strip + progress ring** on the left Beat pane.
  8. Tap **`OA0812`** again in the left pane to reopen the brief: show the new **`Last promise: Share EMI / scheme poster — WhatsApp PDF, saved <today>`** banner at the top with **`Done` / `Partly` / `Not yet` / `N/A`** chips (also editable inside existing item 3 during check-in — still strictly 5 items).
  9. Optional quick flash (5s): open **`/live`** (`Live Board`, read-only, no login; try **`Start DEMO replay`** for clearly labelled in-memory sample events excluded from DB/analytics) and **`/analytics`** (4 tabs: `Overview`, `Outlets`, `BDMs`, `Quality`, dark-theme toggle, global URL-hash filters, `"Table view"` toggles, and `Export CSV`).

---

## Segment 3 — One Thing Deliberately Left Out: The ML Model (`2:30 – 3:30`, 1 min)

- **Screen:** `docs/DECISIONS.md` (`D1` benchmark table).
- **Say:**
  > "The biggest thing I chose **not** to ship is an ML churn model. I ran a leak-free temporal backtest — February to May features predicting June–July drops of 50% or more — on the 314 May-active outlets, with 12-fold leave-one-territory-out CV.
  > - Logistic regression alone hit **25 out of 60** hits (`AUC 0.714`), **but only captured 6.9% of lost revenue**, because it picks tiny shops that churn often.
  > - Even multiplying probability by value (`p_lr × value`) only captured **33.1%**, slightly behind our simple baseline rule at **36.7%** — and plain `value-only` actually beat both at **46.5%**.
  > - So I'm honest about what the baseline is: a **value-at-stake prioritiser, not a churn predictor** (`AUC 0.308`, `5/60` hits is noise vs `6/60`). It ships because its one-line reasons tell the rep what to say at the counter, with zero ML runtime."

---

## Segment 4 — One Real AI Correction from `ai-notes.md` (`3:30 – 4:30`, 1 min)

- **Screen:** `docs/ai-notes.md` entry **`#12`** *(alternative backups: `#1` missing `Mdu` alias or `#19` Rs 48.03L missing secondary billing)*.
- **Say:**
  > "Here's a real mistake AI produced — and how inspecting actual rows caught it.
  > - When I built the first priority score, I used raw percentile rank across all 820 outlets with a `0.55` exponent.
  > - Because **40.0%** of outlets billed **Rs 0**, a single-unit **Rs 68,000** shop from February got pushed up to a **0.37** percentile — so Thanjavur's Top 5 (`BDM006`) put **`OA0070`, `OA0335`, and `OA0469` (Rs 68,000 each, score `42.2`)** ahead of active multi-lakh and crore partners!
  > - I caught it by printing the actual Top 5 rows instead of trusting summary metrics. After switching to `0.7 × (value / territory_p90) + 0.3 × positive-only global percentile`, Top 5 immediately surfaced real value at stake — like **`OA0215` (Rs 1.10 Cr, down 74%)** and **`OA0708` (Rs 2.18 Cr, only 1 visit in 90 days)**. That same row-inspection habit also caught `DEF-07` in visual QA when a long topbar title overlapped the date badge."

---

## Segment 5 — Next Steps (`4:30 – 5:00`, 30s)

- **Screen:** Back to `README.md` *"If I were on site next week"* (or `S2 Beat` screen).
- **Say:**
  > "If I were on site next week, I'd shadow **2 to 3 BDMs** — Thanjavur (`BDM006`), Madurai (`BDM002`), and Vellore (`BDM005`) — for 2 weeks and watch three numbers: **80%+ live adoption**, closed/unavailable visits with `>=20 min` dropping from **49.8% to under 5%**, and **60%+** of priority visits capturing a concrete next action. First additions after that: quick phone capture for the 89 uncallable shops, a manager summary built from `new_visits`, and auth + HTTPS so phone GPS works in the field."
