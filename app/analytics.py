"""Read-only Analytics 2.0 computation layer (pure Python stdlib).

Computes strictly from existing data/clean/*.csv outputs + SQLite new_visits.
Never modifies cleaned data, features, scoring, or backtest results.
All historical visit-log outputs are clearly labelled "old log (not verified)".
"""
from __future__ import annotations

import collections
import csv
import io
import math
from datetime import datetime
from pathlib import Path
from typing import Any


def pearson(xs: list[float], ys: list[float]) -> float:
    n = len(xs)
    if n < 2:
        return 0.0
    mx = sum(xs) / n
    my = sum(ys) / n
    num = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    dx = math.sqrt(sum((x - mx) ** 2 for x in xs))
    dy = math.sqrt(sum((y - my) ** 2 for y in ys))
    return round(num / (dx * dy), 4) if dx and dy else 0.0


def _avg_ranks(vs: list[float]) -> list[float]:
    idx = sorted(range(len(vs)), key=lambda i: vs[i])
    ranks = [0.0] * len(vs)
    i = 0
    while i < len(vs):
        j = i
        while j + 1 < len(vs) and vs[idx[j + 1]] == vs[idx[i]]:
            j += 1
        avg = (i + j) / 2.0 + 1.0
        for k in range(i, j + 1):
            ranks[idx[k]] = avg
        i = j + 1
    return ranks


def spearman(xs: list[float], ys: list[float]) -> float:
    if len(xs) < 2:
        return 0.0
    return pearson(_avg_ranks(xs), _avg_ranks(ys))


def _median(vals: list[float]) -> float:
    if not vals:
        return 0.0
    s = sorted(vals)
    n = len(s)
    mid = n // 2
    if n % 2 == 1:
        return round(s[mid], 2)
    return round((s[mid - 1] + s[mid]) / 2.0, 2)


def _read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8") as f:
        return list(csv.DictReader(f))


class AnalyticsStore:
    def __init__(self, clean_dir: Path) -> None:
        self.clean_dir = clean_dir
        self.features = _read_csv(clean_dir / "outlet_features.csv")
        self.billing = _read_csv(clean_dir / "billing_clean.csv")
        self.visits = _read_csv(clean_dir / "visits_clean.csv")
        self.bdm_quality = _read_csv(clean_dir / "bdm_quality.csv")
        self.pairs = _read_csv(clean_dir / "shared_wall_pairs.csv")
        self.bdms = _read_csv(clean_dir / "bdms_clean.csv")
        self.outlets_by_code = {r["outlet_code"]: r for r in self.features}
        self.months_all = sorted({r["month"] for r in self.billing if r.get("month")})
        self.towns_all = sorted({r["town"] for r in self.features if r.get("town")})
        self.types_all = sorted({r["type"] for r in self.features if r.get("type")})
        self.bdms_list = [
            {"bdm_code": r["bdm_code"], "bdm_name": r["bdm_name"], "territory": r["territory"]}
            for r in sorted(self.bdm_quality, key=lambda x: x["bdm_code"])
        ]

    def available_filters(self) -> dict[str, Any]:
        return {
            "towns": self.towns_all,
            "types": self.types_all,
            "bdms": self.bdms_list,
            "months": self.months_all,
        }

    def _filter_outlets(self, town: str, otype: str, bdm: str) -> list[dict[str, str]]:
        t = town.strip()
        ot = otype.strip()
        bc = bdm.strip()
        out = []
        for r in self.features:
            if t and r["town"] != t:
                continue
            if ot and r["type"] != ot:
                continue
            if bc and r["assigned_bdm_code"] != bc:
                continue
            out.append(r)
        return out

    def _filter_months(self, from_month: str, to_month: str) -> list[str]:
        fm = from_month.strip()
        tm = to_month.strip()
        ms = [m for m in self.months_all if (not fm or m >= fm) and (not tm or m <= tm)]
        return ms if ms else list(self.months_all)

    def _pos_billing(self, outlet_codes: set[str], months: set[str]) -> list[dict[str, str]]:
        out = []
        for r in self.billing:
            if r["outlet_code"] not in outlet_codes:
                continue
            if r["month"] not in months:
                continue
            if int(r.get("units") or 0) > 0 and int(r.get("value") or 0) > 0:
                out.append(r)
        return out

    def overview(self, town: str = "", otype: str = "", bdm: str = "", from_month: str = "", to_month: str = "") -> dict[str, Any]:
        outlets = self._filter_outlets(town, otype, bdm)
        ocodes = {r["outlet_code"] for r in outlets}
        months = self._filter_months(from_month, to_month)
        mset = set(months)
        pos = self._pos_billing(ocodes, mset)

        by_month_val: dict[str, int] = collections.defaultdict(int)
        by_month_units: dict[str, int] = collections.defaultdict(int)
        by_month_active: dict[str, set[str]] = collections.defaultdict(set)
        by_month_type: dict[str, dict[str, int]] = {m: {t: 0 for t in self.types_all} for m in months}
        rev_by_outlet: dict[str, int] = collections.defaultdict(int)

        for r in pos:
            m = r["month"]
            v = int(r["value"])
            u = int(r["units"])
            oc = r["outlet_code"]
            ot = self.outlets_by_code.get(oc, {}).get("type", "")
            by_month_val[m] += v
            by_month_units[m] += u
            by_month_active[m].add(oc)
            rev_by_outlet[oc] += v
            if ot in by_month_type.get(m, {}):
                by_month_type[m][ot] += v

        total_rev = sum(by_month_val.values())
        billed_vals = sorted(rev_by_outlet.values(), reverse=True)
        billed_n = len(billed_vals)
        top20_n = max(1, round(billed_n * 0.2)) if billed_n else 0
        top10_n = max(1, round(billed_n * 0.1)) if billed_n else 0
        top20_share = round(sum(billed_vals[:top20_n]) / total_rev * 100.0, 1) if total_rev else 0.0
        top10_share = round(sum(billed_vals[:top10_n]) / total_rev * 100.0, 1) if total_rev else 0.0

        # Pareto cumulative curve (up to 40 evenly spaced points)
        pareto_pts: list[dict[str, Any]] = []
        if billed_n and total_rev:
            cum = 0
            step = max(1, billed_n // 40)
            for idx, val in enumerate(billed_vals, start=1):
                cum += val
                if idx == 1 or idx == top10_n or idx == top20_n or idx == billed_n or idx % step == 0:
                    pareto_pts.append({
                        "rank": idx,
                        "outlet_pct": round(idx / billed_n * 100.0, 1),
                        "revenue_pct": round(cum / total_rev * 100.0, 1),
                    })

        m_first = months[0] if months else ""
        m_last = months[-1] if months else ""
        m_prev = months[-2] if len(months) >= 2 else ""

        rev_last = by_month_val.get(m_last, 0)
        rev_prev = by_month_val.get(m_prev, 0) if m_prev else 0
        rev_mom_pct = round((rev_last - rev_prev) / rev_prev * 100.0, 1) if rev_prev else None

        act_first = len(by_month_active.get(m_first, set()))
        act_last = len(by_month_active.get(m_last, set()))
        act_prev = len(by_month_active.get(m_prev, set())) if m_prev else 0
        act_mom_pct = round((act_last - act_prev) / act_prev * 100.0, 1) if act_prev else None

        stacked = [
            {
                "month": m,
                "total": by_month_val.get(m, 0),
                "active_outlets": len(by_month_active.get(m, set())),
                "units": by_month_units.get(m, 0),
                "by_type": by_month_type.get(m, {}),
            }
            for m in months
        ]

        return {
            "filters": {"town": town, "type": otype, "bdm": bdm, "from_month": m_first, "to_month": m_last},
            "available_filters": self.available_filters(),
            "types": self.types_all,
            "kpis": {
                "total_revenue_rs": total_rev,
                "total_revenue_cr": round(total_rev / 1e7, 2),
                "revenue_latest_month_rs": rev_last,
                "rev_mom_pct": rev_mom_pct,
                "active_first_month": act_first,
                "active_first_month_label": m_first,
                "active_latest_month": act_last,
                "active_latest_month_label": m_last,
                "active_mom_pct": act_mom_pct,
                "active_change_pct": round((act_last - act_first) / act_first * 100.0, 1) if act_first else None,
                "total_outlets": len(outlets),
                "billed_outlets": billed_n,
                "top10_n": top10_n,
                "top10_share_pct": top10_share,
                "top20_n": top20_n,
                "top20_share_pct": top20_share,
                "units_total": sum(by_month_units.values()),
            },
            "stacked_revenue_by_type": stacked,
            "pareto": pareto_pts,
        }

    def outlets_tab(self, town: str = "", otype: str = "", bdm: str = "", from_month: str = "", to_month: str = "") -> dict[str, Any]:
        outlets = self._filter_outlets(town, otype, bdm)
        ocodes = {r["outlet_code"] for r in outlets}
        months = self._filter_months(from_month, to_month)
        mset = set(months)
        pos = self._pos_billing(ocodes, mset)

        rev_map: dict[str, int] = collections.defaultdict(int)
        months_active_map: dict[str, set[str]] = collections.defaultdict(set)
        for r in pos:
            rev_map[r["outlet_code"]] += int(r["value"])
            months_active_map[r["month"]].add(r["outlet_code"])

        # Cohort retention starting from first selected month (Feb 2026 by default)
        cohort_m = months[0] if months else ""
        cohort_set = months_active_map.get(cohort_m, set())
        cohort_size = len(cohort_set)
        retention = [
            {
                "month": m,
                "retained_count": len(cohort_set & months_active_map.get(m, set())),
                "retained_pct": round(len(cohort_set & months_active_map.get(m, set())) / cohort_size * 100.0, 1)
                if cohort_size
                else 0.0,
            }
            for m in months
        ]

        raw_v: list[float] = []
        nb_v: list[float] = []
        vals: list[float] = []
        b_raw_v: list[float] = []
        b_nb_v: list[float] = []
        b_vals: list[float] = []
        scatter: list[dict[str, Any]] = []

        for r in outlets:
            oc = r["outlet_code"]
            vr = float(r.get("visits_raw_90d") or 0)
            vnb = float(r.get("visits_nonburst_90d") or 0)
            tv = float(rev_map.get(oc, 0))
            raw_v.append(vr)
            nb_v.append(vnb)
            vals.append(tv)
            if tv > 0:
                b_raw_v.append(vr)
                b_nb_v.append(vnb)
                b_vals.append(tv)
            scatter.append({
                "outlet_code": oc,
                "outlet_name": r["outlet_name"],
                "town": r["town"],
                "type": r["type"],
                "bdm_code": r["assigned_bdm_code"],
                "visits_raw_90d": int(vr),
                "visits_nonburst_90d": int(vnb),
                "total_value_6m": int(round(tv)),
                "priority_score": float(r.get("priority_score") or 0),
                "score_bucket": r.get("score_bucket") or "",
            })

        return {
            "filters": {"town": town, "type": otype, "bdm": bdm, "from_month": months[0] if months else "", "to_month": months[-1] if months else ""},
            "scatter": scatter,
            "quadrant_medians": {
                "visits_nonburst_median": _median(b_nb_v),
                "value_median_rs": _median(b_vals),
            },
            "correlations": {
                "all_nonburst": {"n": len(vals), "pearson_r": pearson(nb_v, vals), "spearman_rho": spearman(nb_v, vals)},
                "all_raw": {"n": len(vals), "pearson_r": pearson(raw_v, vals), "spearman_rho": spearman(raw_v, vals)},
                "billed_nonburst": {"n": len(b_vals), "pearson_r": pearson(b_nb_v, b_vals), "spearman_rho": spearman(b_nb_v, b_vals)},
                "billed_raw": {"n": len(b_vals), "pearson_r": pearson(b_raw_v, b_vals), "spearman_rho": spearman(b_raw_v, b_vals)},
            },
            "retention": {
                "cohort_month": cohort_m,
                "cohort_size": cohort_size,
                "series": retention,
            },
        }

    def bdms_tab(self, town: str = "", otype: str = "", bdm: str = "", from_month: str = "", to_month: str = "") -> dict[str, Any]:
        outlets = self._filter_outlets(town, otype, bdm)
        ocodes = {r["outlet_code"] for r in outlets}
        months = self._filter_months(from_month, to_month)
        mset = set(months)
        pos = self._pos_billing(ocodes, mset)

        rev_by_bdm: dict[str, int] = collections.defaultdict(int)
        active_by_bdm: dict[str, set[str]] = collections.defaultdict(set)
        for r in pos:
            bc = self.outlets_by_code.get(r["outlet_code"], {}).get("assigned_bdm_code", "")
            rev_by_bdm[bc] += int(r["value"])
            active_by_bdm[bc].add(r["outlet_code"])

        outlets_by_bdm: dict[str, int] = collections.Counter(r["assigned_bdm_code"] for r in outlets)

        scorecard = []
        for q in self.bdm_quality:
            bc = q["bdm_code"]
            if bdm.strip() and bc != bdm.strip():
                continue
            if (town.strip() or otype.strip()) and outlets_by_bdm.get(bc, 0) == 0:
                continue
            scorecard.append({
                "bdm_code": bc,
                "bdm_name": q["bdm_name"],
                "territory": q["territory"],
                "outlets_in_view": outlets_by_bdm.get(bc, 0),
                "active_outlets_in_view": len(active_by_bdm.get(bc, set())),
                "revenue_rs_in_view": rev_by_bdm.get(bc, 0),
                "visits_raw": int(q["visits_raw"]),
                "burst_visits_off_terr": int(q["burst_visits_off_terr"]),
                "visits_nonburst": int(q["visits_nonburst"]),
                "visits_per_day_raw": float(q["visits_per_day_raw"]),
                "top20_visited_ge4_pct": float(q["top20_visited_ge4_pct"]),
                "exact_00_checkin_pct": float(q["exact_00_checkin_pct"]),
                "blank_duration_pct": float(q["blank_duration_pct"]),
                "closed_ge20m_pct": float(q["closed_ge20m_pct"]),
                "dup_same_day_rows": int(q["dup_same_day_rows"]),
            })

        # Weekday x hour heatmap of old visit log (not verified)
        # Rows 0..6 = Mon..Sun; Cols 0..23 = hour of day
        grid = [[0 for _ in range(24)] for _ in range(7)]
        total_heatmap_rows = 0
        for v in self.visits:
            if bdm.strip() and v["bdm_code"] != bdm.strip():
                continue
            if (town.strip() or otype.strip()) and v["outlet_code"] not in ocodes:
                continue
            d_str = (v.get("visit_date_clean") or "").strip()
            h_str = (v.get("check_in_hour") or "").strip()
            if not d_str or not h_str:
                continue
            try:
                wd = datetime.strptime(d_str, "%Y-%m-%d").weekday()
                hr = int(float(h_str))
            except ValueError:
                continue
            if 0 <= wd <= 6 and 0 <= hr <= 23:
                grid[wd][hr] += 1
                total_heatmap_rows += 1

        max_cell = max((max(row) for row in grid), default=0)
        return {
            "filters": {"town": town, "type": otype, "bdm": bdm, "from_month": months[0] if months else "", "to_month": months[-1] if months else ""},
            "scorecard": scorecard,
            "heatmap": {
                "source_label": "old log (not verified)",
                "weekdays": ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"],
                "hours": list(range(24)),
                "grid": grid,
                "max_cell": max_cell,
                "total_rows": total_heatmap_rows,
            },
        }

    def quality_tab(self, conn: Any, town: str = "", otype: str = "", bdm: str = "") -> dict[str, Any]:
        outlets = self._filter_outlets(town, otype, bdm)
        ocodes = {r["outlet_code"] for r in outlets}

        # Historical duration reliability (old log (not verified))
        cl_tot = cl_20 = ot_tot = ot_20 = 0
        for v in self.visits:
            if bdm.strip() and v["bdm_code"] != bdm.strip():
                continue
            if (town.strip() or otype.strip()) and v["outlet_code"] not in ocodes:
                continue
            if v.get("duration_missing") != "0":
                continue
            try:
                dur = int(float(v.get("duration_mins_clean") or 0))
            except ValueError:
                continue
            if v.get("is_closed_or_unavailable") == "1":
                cl_tot += 1
                if dur >= 20:
                    cl_20 += 1
            else:
                ot_tot += 1
                if dur >= 20:
                    ot_20 += 1

        # Open duplicate pairs (never merged) — 21 coord pairs + OA0329/OA0801 no-coord pair
        open_pairs = []
        for p in self.pairs:
            if bdm.strip() or town.strip() or otype.strip():
                if p["outlet_a"] not in ocodes and p["outlet_b"] not in ocodes:
                    continue
            open_pairs.append({
                "pair": f"{p['outlet_a']} / {p['outlet_b']}",
                "town": p["town"],
                "distance_m": p["distance_m"],
                "pair_type": p["pair_type"],
            })
        if not (bdm.strip() or town.strip() or otype.strip()) or ("OA0329" in ocodes or "OA0801" in ocodes):
            open_pairs.append({
                "pair": "OA0329 / OA0801",
                "town": "Madurai",
                "distance_m": "no coords",
                "pair_type": "name_phone_match_no_coords",
            })

        # App-saved visits ONLY (demo events never enter SQLite!)
        sql = "SELECT checkin_status, last_promise_status, bdm_code, outlet_code FROM new_visits"
        params: list[Any] = []
        if bdm.strip():
            sql += " WHERE bdm_code=?"
            params.append(bdm.strip())
        app_rows = conn.execute(sql, params).fetchall()
        c_map: dict[str, int] = collections.Counter()
        p_map: dict[str, int] = collections.Counter()
        app_total = 0
        for ar in app_rows:
            if (town.strip() or otype.strip()) and ar["outlet_code"] not in ocodes:
                continue
            app_total += 1
            c_map[ar["checkin_status"]] += 1
            pst = (ar["last_promise_status"] or "").strip()
            p_map[pst if pst else "(none)"] += 1

        return {
            "duration_reliability": {
                "source_label": "old log (not verified)",
                "closed_ge20m": cl_20,
                "closed_total": cl_tot,
                "closed_ge20m_pct": round(cl_20 / cl_tot * 100.0, 1) if cl_tot else 0.0,
                "other_ge20m": ot_20,
                "other_total": ot_tot,
                "other_ge20m_pct": round(ot_20 / ot_tot * 100.0, 1) if ot_tot else 0.0,
            },
            "open_duplicates": {
                "pair_count": len(open_pairs),
                "outlet_count": len(open_pairs) * 2,
                "pairs": open_pairs,
            },
            "app_visits_summary": {
                "total_visits": app_total,
                "checkin_counts": [
                    {"status": s, "count": c_map.get(s, 0)}
                    for s in ("verified", "location_ambiguous", "unverifiable")
                ],
                "promise_counts": [
                    {"status": s, "count": p_map.get(s, 0)}
                    for s in ("Done", "Partly", "Not yet", "N/A")
                ],
                "promise_not_recorded": p_map.get("(none)", 0),
            },
        }

    def export_csv(self, tab: str, conn: Any, town: str = "", otype: str = "", bdm: str = "", from_month: str = "", to_month: str = "") -> tuple[str, str]:
        buf = io.StringIO()
        w = csv.writer(buf)
        t = tab.strip().lower()
        if t == "outlets":
            d = self.outlets_tab(town, otype, bdm, from_month, to_month)
            w.writerow(["outlet_code", "outlet_name", "town", "type", "bdm_code", "visits_nonburst_90d_old_log", "visits_raw_90d_old_log", "revenue_rs_in_window", "priority_score", "score_bucket"])
            for r in d["scatter"]:
                w.writerow([r["outlet_code"], r["outlet_name"], r["town"], r["type"], r["bdm_code"], r["visits_nonburst_90d"], r["visits_raw_90d"], r["total_value_6m"], r["priority_score"], r["score_bucket"]])
            return "analytics_outlets.csv", buf.getvalue()
        if t == "bdms":
            d = self.bdms_tab(town, otype, bdm, from_month, to_month)
            w.writerow(["bdm_code", "bdm_name", "territory", "outlets_in_view", "active_outlets_in_view", "revenue_rs_in_view", "visits_raw_old_log", "burst_visits_off_terr", "visits_nonburst_old_log", "top20_visited_ge4_pct", "exact_00_checkin_pct", "blank_duration_pct", "closed_ge20m_pct"])
            for r in d["scorecard"]:
                w.writerow([r["bdm_code"], r["bdm_name"], r["territory"], r["outlets_in_view"], r["active_outlets_in_view"], r["revenue_rs_in_view"], r["visits_raw"], r["burst_visits_off_terr"], r["visits_nonburst"], r["top20_visited_ge4_pct"], r["exact_00_checkin_pct"], r["blank_duration_pct"], r["closed_ge20m_pct"]])
            return "analytics_bdms.csv", buf.getvalue()
        if t == "quality":
            d = self.quality_tab(conn, town, otype, bdm)
            w.writerow(["pair", "town", "distance_m", "pair_type"])
            for p in d["open_duplicates"]["pairs"]:
                w.writerow([p["pair"], p["town"], p["distance_m"], p["pair_type"]])
            return "analytics_quality_duplicates.csv", buf.getvalue()
        # default overview
        d = self.overview(town, otype, bdm, from_month, to_month)
        w.writerow(["month", "total_revenue_rs", "active_outlets", "units"] + d["types"])
        for row in d["stacked_revenue_by_type"]:
            w.writerow([row["month"], row["total"], row["active_outlets"], row["units"]] + [row["by_type"].get(tp, 0) for tp in d["types"]])
        return "analytics_overview.csv", buf.getvalue()
