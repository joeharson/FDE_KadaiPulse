"""Phase 2: Feature engineering, per-Type profile, BDM quality table, and
transparent rule-based priority scoring.

Pure Python stdlib so the eventual app has minimal runtime dependencies.
All inputs come from data/clean/. Never modifies data/raw/.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import re
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from statistics import mean, median, pstdev
from typing import Any

CLEAN_DIR = Path("data/clean")
DEFAULT_AS_OF = "2026-07-31"


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def write_csv(path: Path, rows: list[dict[str, Any]], fieldnames: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        for r in rows:
            w.writerow(r)


def format_inr_short(val: float) -> str:
    if val <= 0:
        return "Rs 0"
    if val >= 1e7:
        return f"Rs {val / 1e7:.2f} Cr"
    if val >= 1e5:
        return f"Rs {val / 1e5:.1f}L"
    return f"Rs {val:,.0f}"


def month_diff(m_later: str, m_earlier: str) -> int:
    y1, mo1 = int(m_later[:4]), int(m_later[5:7])
    y2, mo2 = int(m_earlier[:4]), int(m_earlier[5:7])
    return (y1 - y2) * 12 + (mo1 - mo2)


def prev_month(m: str, n: int = 1) -> str:
    y, mo = int(m[:4]), int(m[5:7])
    total = y * 12 + (mo - 1) - n
    return f"{total // 12:04d}-{total % 12 + 1:02d}"


def lin_slope(ys: list[float]) -> float:
    n = len(ys)
    if n < 2:
        return 0.0
    xs = list(range(n))
    mx, my = mean(xs), mean(ys)
    num = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    den = sum((x - mx) ** 2 for x in xs)
    return num / den if den else 0.0


def percentile_ranks(values: list[float]) -> list[float]:
    """Return average-tie percentile rank in [0, 1] for each value."""
    n = len(values)
    if n == 0:
        return []
    if n == 1:
        return [1.0]
    order = sorted(range(n), key=lambda i: values[i])
    ranks = [0.0] * n
    i = 0
    while i < n:
        j = i
        while j < n and values[order[j]] == values[order[i]]:
            j += 1
        avg_rank = (i + j - 1) / 2.0
        pct = avg_rank / (n - 1)
        for k in range(i, j):
            ranks[order[k]] = pct
        i = j
    return ranks


def compute_priority_score(
    total_value_6m: float,
    value_at_stake: float,
    months_billed_6m: int,
    months_since_last_bill: int | None,
    mom_pct_change: float | None,
    trend_3m_slope: float,
    val_cv: float | None,
    days_since_last_visit: int | None,
    visits_nonburst_90d: int,
) -> tuple[float, float, float, str]:
    """Transparent weighted rule score: value_at_stake * lapse_risk * neglect.

    Returns (score_0_100, lapse_risk, neglect_factor, score_bucket).
    """
    # 1. Lapse risk (0.10 to 1.00)
    if months_billed_6m == 0 or months_since_last_bill is None:
        lapse_risk = 0.12
        bucket = "never_billed"
    elif months_since_last_bill >= 2:
        lapse_risk = 1.00
        bucket = "lapsed_2m_plus"
    elif months_since_last_bill == 1:
        lapse_risk = 0.85
        bucket = "missed_last_month"
    elif mom_pct_change is not None and mom_pct_change <= -0.40:
        lapse_risk = 0.70
        bucket = "sharp_drop"
    elif mom_pct_change is not None and mom_pct_change <= -0.15:
        lapse_risk = 0.50
        bucket = "mild_drop"
    elif trend_3m_slope < 0 or (val_cv is not None and val_cv > 0.6):
        lapse_risk = 0.42
        bucket = "volatile_or_sliding"
    else:
        lapse_risk = 0.28
        bucket = "steady_active"

    # 2. Neglect factor based on NON-BURST visit recency & count (0.30 to 1.00)
    if days_since_last_visit is None or days_since_last_visit >= 45:
        neglect = 1.00
    elif days_since_last_visit >= 30:
        neglect = 0.85
    elif days_since_last_visit >= 15:
        neglect = 0.65
    elif days_since_last_visit >= 7:
        neglect = 0.48
    else:
        neglect = 0.32

    if total_value_6m > 0 and visits_nonburst_90d <= 3:
        neglect = min(1.00, neglect + 0.18)

    # 3. Multiplicative combination matching brief: lapse_risk * value_at_stake * neglect
    raw = value_at_stake * lapse_risk * neglect
    score = round(min(100.0, raw * 100.0), 1)
    return score, round(lapse_risk, 3), round(neglect, 3), bucket


def make_counter_reason(feat: dict[str, Any], as_of_month: str) -> str:
    """Generate a single plain-language line a BDM can say aloud at the counter."""
    val_6m = float(feat["total_value_6m"])
    val_last = float(feat["val_last_month"])
    val_prev = float(feat["val_prev_month"])
    mslb = feat["months_since_last_bill"]
    mom = feat["mom_pct_change"]
    dslv = feat["days_since_last_visit"]
    v90 = int(feat["visits_nonburst_90d"])
    last_bill_mo = feat["last_billing_month"]
    paired_code = feat["paired_outlet_code"]
    paired_note = f" (also listed as {paired_code})" if paired_code else ""
    avg_mo = float(feat["avg_monthly_val_active"])

    if int(feat["months_billed_6m"]) == 0:
        if paired_code:
            return f"No orders recorded under this code in 6 months{paired_note} — confirm which account you bill under."
        return "No orders in the last 6 months — check what would make sense to restart or pause this account."

    if mslb not in (None, "") and int(mslb) >= 2:
        return (
            f"We missed your orders since {last_bill_mo} (you averaged {format_inr_short(avg_mo)}/mo before) "
            f"— what changed and how can we help restart?"
        )

    if mslb not in (None, "") and int(mslb) == 1:
        return (
            f"You ordered {format_inr_short(val_prev)} last month but nothing in {as_of_month} "
            f"— what held the order back?"
        )

    if mom not in (None, "") and float(mom) <= -0.15:
        drop_pct = abs(float(mom)) * 100
        return (
            f"Orders dropped {drop_pct:.0f}% vs last month ({format_inr_short(val_prev)} to {format_inr_short(val_last)}) "
            f"— is it price, stock mix, or demand?"
        )

    if v90 <= 3 and val_6m >= 5e6:
        return (
            f"You've done {format_inr_short(val_6m)} in 6 months and we've only met {v90} time(s) recently "
            f"— checking in on stock and next month's plan."
        )

    if dslv not in (None, "") and int(dslv) >= 21:
        return (
            f"It's been {int(dslv)} days since our last check-in on your {format_inr_short(avg_mo)}/mo business "
            f"— what models do you need next?"
        )

    if float(feat["trend_3m_slope"]) < 0:
        return (
            f"Orders have softened over the last 3 months ({format_inr_short(val_last)} in {as_of_month}) "
            f"— let's review which models are moving."
        )

    return (
        f"Steady partner ({format_inr_short(val_last)} in {as_of_month}, avg {format_inr_short(avg_mo)}/mo) "
        f"— confirm stock levels and next order."
    )


def norm_outlet_name(s: str) -> str:
    s = re.sub(r"\s+", " ", s.strip().lower())
    return re.sub(r"\s*-\s*branch$", "", s).strip()


def build_all(clean_dir: Path = CLEAN_DIR, as_of_str: str = DEFAULT_AS_OF) -> dict[str, Any]:
    as_of_dt = datetime.strptime(as_of_str, "%Y-%m-%d").date()
    as_of_month = as_of_str[:7]
    prev_m = prev_month(as_of_month, 1)
    win_months = [prev_month(as_of_month, i) for i in range(5, -1, -1)]
    last3_months = win_months[-3:]

    bdms = read_csv(clean_dir / "bdms_clean.csv")
    outlets = read_csv(clean_dir / "outlets_clean.csv")
    billing = read_csv(clean_dir / "billing_clean.csv")
    visits = read_csv(clean_dir / "visits_clean.csv")
    pairs = read_csv(clean_dir / "shared_wall_pairs.csv")

    # Duplicate-suspect pairs (NEVER merged in data/clean/):
    # Rule A: exact 0.0m same-owner pairs from shared_wall_pairs.csv (20 pairs)
    # Rule B: normalised name (stripped of '- branch') + same clean 10-digit phone
    #         within OA0798..OA0820 vs earlier codes (catches OA0329/OA0801 with no coords!)
    dup_pair_records: dict[tuple[str, str], str] = {}
    for p in pairs:
        if float(p["distance_m"]) == 0.0 and p["same_owner"] == "1":
            key = tuple(sorted((p["outlet_a"], p["outlet_b"])))
            dup_pair_records[key] = "same_pin_0m_same_owner"

    tail_outlets = [o for o in outlets if int(o["outlet_code"][2:]) >= 798]
    early_outlets = [o for o in outlets if int(o["outlet_code"][2:]) < 798]
    for t in tail_outlets:
        tn, tp = norm_outlet_name(t["outlet_name_clean"]), t["phone_clean"]
        if not tn or not tp:
            continue
        for e in early_outlets:
            if norm_outlet_name(e["outlet_name_clean"]) == tn and e["phone_clean"] == tp:
                key = tuple(sorted((e["outlet_code"], t["outlet_code"])))
                if key in dup_pair_records:
                    dup_pair_records[key] = "same_pin_0m_and_name_phone"
                else:
                    dup_pair_records[key] = "name_phone_match_no_coords"

    exact_pair_map: dict[str, str] = {}
    dup_rule_map: dict[str, str] = {}
    for (a, b), rule in dup_pair_records.items():
        exact_pair_map[a] = b
        exact_pair_map[b] = a
        dup_rule_map[a] = rule
        dup_rule_map[b] = rule

    # Filter billing up to as_of_month (no future leakage)
    bill_by_outlet_month: dict[str, dict[str, tuple[int, float]]] = defaultdict(dict)
    outlet_pos_rows: dict[str, list[dict[str, str]]] = defaultdict(list)
    for r in billing:
        if r["month"] > as_of_month:
            continue
        oc = r["outlet_code"]
        u = int(r["units"])
        v = float(r["value"])
        bill_by_outlet_month[oc][r["month"]] = (u, v)
        if u > 0:
            outlet_pos_rows[oc].append(r)

    # Filter visits up to as_of_date
    visits_up_to = [
        v for v in visits if v["visit_date_clean"] and v["visit_date_clean"] <= as_of_str
    ]
    burst_rows_removed = sum(1 for v in visits_up_to if v["is_off_territory_burst"] == "1")
    visits_raw_by_outlet: dict[str, list[dict[str, str]]] = defaultdict(list)
    visits_nb_by_outlet: dict[str, list[dict[str, str]]] = defaultdict(list)
    for v in visits_up_to:
        oc = v["outlet_code"]
        visits_raw_by_outlet[oc].append(v)
        if v["is_off_territory_burst"] == "0":
            visits_nb_by_outlet[oc].append(v)

    # Territory totals for shares
    terr_total_val: dict[str, float] = defaultdict(float)
    terr_total_nb_visits: dict[str, int] = defaultdict(int)
    outlet_town_map = {o["outlet_code"]: o["town_clean"] for o in outlets}
    for o in outlets:
        oc = o["outlet_code"]
        t = o["town_clean"]
        terr_total_val[t] += sum(v for m, (_, v) in bill_by_outlet_month[oc].items() if m in win_months)
        terr_total_nb_visits[t] += len(visits_nb_by_outlet[oc])
    global_total_val = sum(terr_total_val.values())

    # --- 1. Build outlet feature table ---
    features: list[dict[str, Any]] = []
    for o in outlets:
        oc = o["outlet_code"]
        t = o["town_clean"]
        m_map = bill_by_outlet_month[oc]
        vals_6m = [m_map.get(m, (0, 0.0))[1] for m in win_months]
        units_6m = [m_map.get(m, (0, 0.0))[0] for m in win_months]
        pos_months = [m for m in win_months if m_map.get(m, (0, 0.0))[0] > 0]
        pos_vals = [m_map[m][1] for m in pos_months]

        total_val = sum(vals_6m)
        total_units = sum(units_6m)
        avg_val_active = mean(pos_vals) if pos_vals else 0.0
        val_last = m_map.get(as_of_month, (0, 0.0))[1]
        val_prev = m_map.get(prev_m, (0, 0.0))[1]
        if val_prev > 0:
            mom_pct: float | None = (val_last - val_prev) / val_prev
        elif val_last > 0:
            mom_pct = None  # restarted from 0
        else:
            mom_pct = None

        last3_vals = [m_map.get(m, (0, 0.0))[1] for m in last3_months]
        slope_3m = lin_slope(last3_vals)
        val_cv: float | None = (pstdev(pos_vals) / mean(pos_vals)) if len(pos_vals) >= 2 and mean(pos_vals) > 0 else None
        last_bill_mo = max(pos_months) if pos_months else ""
        mslb: int | None = month_diff(as_of_month, last_bill_mo) if last_bill_mo else None
        avg_unit_price = (total_val / total_units) if total_units > 0 else None

        # Non-burst visits for days_since_last_visit & visit effort!
        v_raw = visits_raw_by_outlet[oc]
        v_nb = visits_nb_by_outlet[oc]
        v_nb_sorted = sorted(v_nb, key=lambda x: (x["visit_date_clean"], x["check_in_clean"], x["visit_id"]))
        v_raw_sorted = sorted(v_raw, key=lambda x: (x["visit_date_clean"], x["check_in_clean"], x["visit_id"]))
        last_v = v_nb_sorted[-1] if v_nb_sorted else (v_raw_sorted[-1] if v_raw_sorted else None)

        if v_nb_sorted:
            last_nb_dt = datetime.strptime(v_nb_sorted[-1]["visit_date_clean"], "%Y-%m-%d").date()
            dslv: int | None = (as_of_dt - last_nb_dt).days
            closed_rate = sum(int(x["is_closed_or_unavailable"]) for x in v_nb_sorted) / len(v_nb_sorted)
        else:
            dslv = None
            closed_rate = None

        terr_val_share = (total_val / terr_total_val[t]) if terr_total_val[t] > 0 else 0.0
        terr_visit_share = (len(v_nb_sorted) / terr_total_nb_visits[t]) if terr_total_nb_visits[t] > 0 else 0.0
        effort_vs_value_gap = terr_visit_share - terr_val_share  # >0 over-visited, <0 under-visited

        tenure_months = ""
        if o["onboarded_clean"]:
            od = datetime.strptime(o["onboarded_clean"], "%Y-%m-%d").date()
            tenure_months = round((as_of_dt - od).days / 30.44, 1)

        st = o["status_clean"]
        status_mismatch = int(
            (st in ("Inactive", "Dormant", "Hold") and val_last > 0)
            or (st == "Active" and len(pos_months) == 0)
        )

        # Price tier label
        if avg_unit_price is None:
            price_tier = "none"
        elif avg_unit_price <= 72000:
            price_tier = "entry (62k-68k)"
        elif avg_unit_price <= 100000:
            price_tier = "mid (79k-94k)"
        else:
            price_tier = "premium (129k)"

        features.append({
            "outlet_code": oc,
            "outlet_name": o["outlet_name_clean"] or f"(Unnamed {oc})",
            "type": o["type"],
            "town": t,
            "assigned_bdm_code": o["assigned_bdm_code"],
            "bdm_mapping_conflict": o["bdm_mapping_conflict"],
            "status_clean": st,
            "status_billing_mismatch": status_mismatch,
            "credit_days_clean": o["credit_days_clean"],
            "credit_days_flag": o["credit_days_flag"],
            "tenure_months": tenure_months,
            "coords_flag": o["coords_flag"],
            "neighbours_within_50m": o["neighbours_within_50m"],
            "is_same_owner_0m_pair": o["is_same_owner_0m_pair"],
            "paired_outlet_code": exact_pair_map.get(oc, ""),
            "duplicate_pair_rule": dup_rule_map.get(oc, ""),
            "total_value_6m": round(total_val, 0),
            "total_units_6m": total_units,
            "avg_monthly_val_active": round(avg_val_active, 0),
            "val_last_month": round(val_last, 0),
            "val_prev_month": round(val_prev, 0),
            "mom_pct_change": round(mom_pct, 4) if mom_pct is not None else "",
            "trend_3m_slope": round(slope_3m, 0),
            "val_cv": round(val_cv, 3) if val_cv is not None else "",
            "months_billed_6m": len(pos_months),
            "last_billing_month": last_bill_mo,
            "months_since_last_bill": mslb if mslb is not None else "",
            "avg_unit_price": round(avg_unit_price, 0) if avg_unit_price is not None else "",
            "price_tier": price_tier,
            "territory_value_share": round(terr_val_share, 4),
            "territory_visit_share_nb": round(terr_visit_share, 4),
            "effort_vs_value_gap": round(effort_vs_value_gap, 4),
            "visits_raw_90d": len(v_raw),
            "burst_visits_excluded": len(v_raw) - len(v_nb),
            "visits_nonburst_90d": len(v_nb),
            "days_since_last_visit": dslv if dslv is not None else "",
            "closed_unavail_rate_nb": round(closed_rate, 3) if closed_rate is not None else "",
            "last_visit_date": last_v["visit_date_clean"] if last_v else "",
            "last_visit_purpose": last_v["purpose_clean"] if last_v else "",
            "last_visit_remarks": last_v["remarks_clean"] if last_v else "",
            "last_visit_was_burst": last_v["is_off_territory_burst"] if last_v else "",
        })

    # Compute value_at_stake from actual money at risk (NOT raw percentile inflated by 40% Rs 0 outlets).
    # Blend: 70% share vs territory 90th-percentile billed outlet (capped at 1.0)
    #      + 30% percentile rank among POSITIVE-billing outlets globally.
    pos_vals_global = [float(f["total_value_6m"]) for f in features if float(f["total_value_6m"]) > 0]
    global_pos_rank_map: dict[int, float] = {}
    pos_indices = [i for i, f in enumerate(features) if float(f["total_value_6m"]) > 0]
    pos_pcts = percentile_ranks([float(features[i]["total_value_6m"]) for i in pos_indices])
    for idx, pct in zip(pos_indices, pos_pcts):
        global_pos_rank_map[idx] = pct

    by_terr_idx: dict[str, list[int]] = defaultdict(list)
    for i, f in enumerate(features):
        by_terr_idx[f["town"]].append(i)
    terr_p90: dict[str, float] = {}
    for t, idxs in by_terr_idx.items():
        tp_pos = sorted(float(features[i]["total_value_6m"]) for i in idxs if float(features[i]["total_value_6m"]) > 0)
        if tp_pos:
            k = min(len(tp_pos) - 1, int(math.floor(0.9 * (len(tp_pos) - 1))))
            terr_p90[t] = tp_pos[k]
        else:
            terr_p90[t] = 1.0

    for i, f in enumerate(features):
        v6 = float(f["total_value_6m"])
        if v6 <= 0:
            vas = 0.0
        else:
            ratio_p90 = min(1.0, v6 / max(1.0, terr_p90[f["town"]]))
            vas = 0.7 * ratio_p90 + 0.3 * global_pos_rank_map[i]
        score, lapse, neglect, bucket = compute_priority_score(
            total_value_6m=v6,
            value_at_stake=vas,
            months_billed_6m=int(f["months_billed_6m"]),
            months_since_last_bill=int(f["months_since_last_bill"]) if f["months_since_last_bill"] != "" else None,
            mom_pct_change=float(f["mom_pct_change"]) if f["mom_pct_change"] != "" else None,
            trend_3m_slope=float(f["trend_3m_slope"]),
            val_cv=float(f["val_cv"]) if f["val_cv"] != "" else None,
            days_since_last_visit=int(f["days_since_last_visit"]) if f["days_since_last_visit"] != "" else None,
            visits_nonburst_90d=int(f["visits_nonburst_90d"]),
        )
        f["value_at_stake"] = round(vas, 3)
        f["lapse_risk"] = lapse
        f["neglect_factor"] = neglect
        f["score_bucket"] = bucket
        f["priority_score"] = score
        f["counter_reason"] = make_counter_reason(f, as_of_month)

    # --- 2. Build BDM beat ranking showing each flagged duplicate pair as ONE entry ---
    # When BOTH outlets in a folded pair have billing (4 pairs), combine both codes'
    # billing into the PRIMARY's beat ranking values so total beat value == Rs 200.04 Cr!
    # Raw single-code rows in outlets_clean.csv and outlet_features.csv stay UNMERGED.
    feat_map = {f["outlet_code"]: f for f in features}
    hidden_secondary: set[str] = set()
    pair_display_note: dict[str, str] = {}
    pair_combined_extra: dict[str, dict[str, float]] = {}
    both_billed_pairs: list[dict[str, Any]] = []
    for (a, b), rule in sorted(dup_pair_records.items()):
        fa, fb = feat_map[a], feat_map[b]
        va, vb = float(fa["total_value_6m"]), float(fb["total_value_6m"])
        if (va, -int(a[2:])) >= (vb, -int(b[2:])):
            prim, sec = a, b
        else:
            prim, sec = b, a
        fp, fs = feat_map[prim], feat_map[sec]
        hidden_secondary.add(sec)
        v_prim = float(fp["total_value_6m"])
        v_sec = float(fs["total_value_6m"])
        pair_combined_extra[prim] = {
            "total_value_6m": v_prim + v_sec,
            "val_last_month": float(fp["val_last_month"]) + float(fs["val_last_month"]),
            "val_prev_month": float(fp["val_prev_month"]) + float(fs["val_prev_month"]),
        }
        if v_prim > 0 and v_sec > 0:
            both_billed_pairs.append({
                "primary": prim,
                "secondary": sec,
                "town": fp["town"],
                "primary_value_6m": int(round(v_prim)),
                "secondary_value_6m": int(round(v_sec)),
                "combined_value_6m": int(round(v_prim + v_sec)),
            })
            pair_display_note[prim] = (
                f"Also listed as {sec} ({fs['outlet_name']}, {format_inr_short(v_sec)} 6-mo; "
                f"combined {format_inr_short(v_prim + v_sec)})"
            )
        else:
            pair_display_note[prim] = (
                f"Also listed as {sec} ({fs['outlet_name']}, {format_inr_short(v_sec)} 6-mo)"
            )

    ranking_rows: list[dict[str, Any]] = []
    for bc in sorted({b["bdm_code"] for b in bdms}):
        mine = [f for f in features if f["assigned_bdm_code"] == bc and f["outlet_code"] not in hidden_secondary]
        mine.sort(key=lambda x: (-float(x["priority_score"]), -float(x["total_value_6m"]), x["outlet_code"]))
        for rank, f in enumerate(mine, 1):
            oc = f["outlet_code"]
            comb = pair_combined_extra.get(oc)
            ranking_rows.append({
                "bdm_code": bc,
                "rank_in_bdm": rank,
                "outlet_code": oc,
                "outlet_name": f["outlet_name"],
                "town": f["town"],
                "type": f["type"],
                "priority_score": f["priority_score"],
                "score_bucket": f["score_bucket"],
                "value_at_stake": f["value_at_stake"],
                "lapse_risk": f["lapse_risk"],
                "neglect_factor": f["neglect_factor"],
                "total_value_6m": round(comb["total_value_6m"], 0) if comb else f["total_value_6m"],
                "total_value_6m_single_code": f["total_value_6m"],
                "val_last_month": round(comb["val_last_month"], 0) if comb else f["val_last_month"],
                "val_prev_month": round(comb["val_prev_month"], 0) if comb else f["val_prev_month"],
                "months_since_last_bill": f["months_since_last_bill"],
                "visits_nonburst_90d": f["visits_nonburst_90d"],
                "days_since_last_visit": f["days_since_last_visit"],
                "paired_outlet_code": f["paired_outlet_code"],
                "duplicate_pair_rule": f["duplicate_pair_rule"],
                "pair_display_note": pair_display_note.get(oc, ""),
                "coords_flag": f["coords_flag"],
                "counter_reason": f["counter_reason"],
            })

    # --- 3. Per-Type profile table (grounds Phase 3 type-specific checklists) ---
    type_rows: list[dict[str, Any]] = []
    types_ordered = ["General Trade", "Mobile Specialist", "Premium Reseller", "Multi-Yard"]
    total_all_nb_visits = sum(int(f["visits_nonburst_90d"]) for f in features)
    for t in types_ordered:
        grp = [f for f in features if f["type"] == t]
        ever = [f for f in grp if int(f["months_billed_6m"]) > 0]
        active_last = [f for f in grp if float(f["val_last_month"]) > 0]
        lapsed = [f for f in ever if float(f["val_last_month"]) == 0]
        # Unit-level billing rows for this type
        pos_rows_t = []
        for f in grp:
            pos_rows_t.extend(outlet_pos_rows[f["outlet_code"]])
        units_per_bill = [int(r["units"]) for r in pos_rows_t]
        tot_u = sum(units_per_bill)
        tot_v = sum(float(r["value"]) for r in pos_rows_t)
        u_entry = sum(int(r["units"]) for r in pos_rows_t if float(r["avg_unit_price"]) <= 68000)
        u_mid = sum(int(r["units"]) for r in pos_rows_t if 68000 < float(r["avg_unit_price"]) <= 94000)
        u_prem = sum(int(r["units"]) for r in pos_rows_t if float(r["avg_unit_price"]) > 94000)
        nb_visits_t = sum(int(f["visits_nonburst_90d"]) for f in grp)
        closed_rates = [float(f["closed_unavail_rate_nb"]) for f in grp if f["closed_unavail_rate_nb"] != ""]
        cred_cnt = Counter(f["credit_days_clean"] or "blank" for f in grp)
        type_rows.append({
            "type": t,
            "outlets_total": len(grp),
            "outlets_ever_billed": len(ever),
            "ever_billed_rate_pct": round(len(ever) / len(grp) * 100, 1),
            "active_latest_month": len(active_last),
            "active_rate_of_all_pct": round(len(active_last) / len(grp) * 100, 1),
            "lapse_rate_of_ever_billed_pct": round(len(lapsed) / len(ever) * 100, 1) if ever else 0.0,
            "units_per_bill_mean": round(mean(units_per_bill), 1) if units_per_bill else 0.0,
            "units_per_bill_median": round(median(units_per_bill), 1) if units_per_bill else 0.0,
            "avg_unit_price_weighted": round(tot_v / tot_u, 0) if tot_u else 0,
            "entry_unit_share_pct": round(u_entry / tot_u * 100, 1) if tot_u else 0.0,
            "mid_unit_share_pct": round(u_mid / tot_u * 100, 1) if tot_u else 0.0,
            "premium_unit_share_pct": round(u_prem / tot_u * 100, 1) if tot_u else 0.0,
            "avg_6m_val_per_billed_cr_l": format_inr_short(mean(float(f["total_value_6m"]) for f in ever)) if ever else "Rs 0",
            "value_share_pct": round(tot_v / global_total_val * 100, 1) if global_total_val else 0.0,
            "visit_share_nb_pct": round(nb_visits_t / total_all_nb_visits * 100, 1) if total_all_nb_visits else 0.0,
            "avg_visits_nb_per_outlet": round(nb_visits_t / len(grp), 1),
            "closed_unavail_rate_pct": round(mean(closed_rates) * 100, 1) if closed_rates else 0.0,
            "credit_0_or_cod": cred_cnt["0"],
            "credit_15": cred_cnt["15"],
            "credit_30": cred_cnt["30"],
            "credit_45": cred_cnt["45"],
            "credit_blank": cred_cnt["blank"],
        })

    # --- 4. BDM-level quality table ---
    bdm_rows: list[dict[str, Any]] = []
    v_by_bdm: dict[str, list[dict[str, str]]] = defaultdict(list)
    for v in visits_up_to:
        v_by_bdm[v["bdm_code"]].append(v)

    for b in bdms:
        bc = b["bdm_code"]
        vr = v_by_bdm[bc]
        vr_nb = [x for x in vr if x["is_off_territory_burst"] == "0"]
        my_outlets = [f for f in features if f["assigned_bdm_code"] == bc and float(f["total_value_6m"]) > 0]
        my_outlets.sort(key=lambda x: -float(x["total_value_6m"]))
        top_n = max(1, math.ceil(len(my_outlets) * 0.2))
        top20 = my_outlets[:top_n]
        top20_visited_ge4 = sum(1 for f in top20 if int(f["visits_nonburst_90d"]) >= 4)
        top20_share_of_visits = (
            sum(int(f["visits_nonburst_90d"]) for f in top20)
            / max(1, sum(int(f["visits_nonburst_90d"]) for f in features if f["assigned_bdm_code"] == bc))
            * 100
        )
        non_blank_ci = [x for x in vr if x["check_in_missing"] == "0"]
        non_blank_dur = [x for x in vr if x["duration_missing"] == "0"]
        closed_nb = [x for x in vr if x["is_closed_or_unavailable"] == "1" and x["duration_missing"] == "0"]
        active_days = len({x["visit_date_clean"] for x in vr if x["visit_date_clean"]})
        bdm_rows.append({
            "bdm_code": bc,
            "bdm_name": b["bdm_name"],
            "territory": b["territory"],
            "visits_raw": len(vr),
            "burst_visits_off_terr": len(vr) - len(vr_nb),
            "visits_nonburst": len(vr_nb),
            "active_days_raw": active_days,
            "visits_per_day_raw": round(len(vr) / active_days, 2) if active_days else 0.0,
            "top20_billed_outlets": len(top20),
            "top20_visited_ge4_pct": round(top20_visited_ge4 / len(top20) * 100, 1),
            "share_nb_visits_to_top20_pct": round(top20_share_of_visits, 1),
            "exact_00_checkin_pct": round(sum(int(x["check_in_is_round_00"]) for x in non_blank_ci) / max(1, len(non_blank_ci)) * 100, 1),
            "blank_duration_pct": round(sum(int(x["duration_missing"]) for x in vr) / max(1, len(vr)) * 100, 1),
            "sunday_visits": sum(int(x["is_sunday"]) for x in vr),
            "night_visits": sum(int(x["check_in_is_night"]) for x in vr),
            "burst_5min_rows": sum(int(x["is_burst_5min"]) for x in vr),
            "dup_same_day_rows": sum(int(x["is_dup_bdm_outlet_date"]) for x in vr),
            "closed_ge20m_pct": round(sum(int(x["closed_with_long_duration"]) for x in closed_nb) / max(1, len(closed_nb)) * 100, 1),
        })

    # Write outputs
    write_csv(clean_dir / "outlet_features.csv", features, list(features[0].keys()))
    write_csv(clean_dir / "outlet_priority_ranking.csv", ranking_rows, list(ranking_rows[0].keys()))
    write_csv(clean_dir / "outlet_type_profile.csv", type_rows, list(type_rows[0].keys()))
    write_csv(clean_dir / "bdm_quality.csv", bdm_rows, list(bdm_rows[0].keys()))

    meta = {
        "as_of_date": as_of_str,
        "billing_window": win_months,
        "visits_up_to_as_of": len(visits_up_to),
        "burst_rows_excluded_from_features": burst_rows_removed,
        "total_outlets_in_features": len(features),
        "total_entries_in_ranking": len(ranking_rows),
        "total_beat_value_6m": int(round(sum(float(r["total_value_6m"]) for r in ranking_rows))),
        "both_billed_folded_pairs": both_billed_pairs,
        "same_pin_secondary_folded_in_ranking": len(hidden_secondary),
        "score_buckets": dict(Counter(f["score_bucket"] for f in features).most_common()),
        "status_billing_mismatches": sum(int(f["status_billing_mismatch"]) for f in features),
    }
    (clean_dir / "phase2_summary.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return meta


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--as-of-date", default=DEFAULT_AS_OF)
    args = ap.parse_args()
    summary = build_all(CLEAN_DIR, args.as_of_date)
    print(json.dumps(summary, indent=2))
