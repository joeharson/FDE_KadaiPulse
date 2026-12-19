"""FastAPI server for The Counter Conversation."""
from __future__ import annotations

import asyncio
import csv
import json
import math
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app.analytics import AnalyticsStore

from app.checkin import evaluate_checkin, haversine_m, is_outlet_inherently_ambiguous
from app.checklists import MAX_CHECKLIST_ITEMS, get_checklist_for_type
from app.config import (
    CLEAN_DIR,
    DB_PATH,
    DEFAULT_AS_OF_DATE,
    DEFAULT_BEAT_LIMIT,
    GPS_MAX_ACCURACY_M,
    GPS_MAX_RADIUS_M,
    GPS_VERIFIED_RADIUS_M,
    NEARBY_NEXT_RADIUS_M,
    NEIGHBOUR_RADIUS_M,
    STATIC_DIR,
)
from app.db import ensure_migrations, get_conn, seed_db
from app.events import DemoReplayController, EventBroadcaster, format_sse


SLIPPING_BUCKETS = {"sharp_drop", "mild_drop", "missed_last_month", "volatile_or_sliding"}


def _credit_label(credit_days: int | None, credit_flag: str) -> str:
    if credit_flag == "missing" or credit_days is None:
        return "Not recorded — confirm with owner"
    if credit_flag == "cod_mapped_to_0":
        return "COD (0 credit days)"
    if credit_days == 0:
        return "0 credit days"
    return f"{credit_days} credit days"


def _prev_months(as_of_date: str, count: int = 6) -> list[str]:
    y, m = int(as_of_date[:4]), int(as_of_date[5:7])
    total = y * 12 + (m - 1)
    out = []
    for i in range(count - 1, -1, -1):
        t = total - i
        out.append(f"{t // 12:04d}-{t % 12 + 1:02d}")
    return out


def _parse_iso(ts: str) -> datetime:
    s = ts.strip()
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    dt = datetime.fromisoformat(s)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def _pearson(xs: list[float], ys: list[float]) -> float:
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


def _spearman(xs: list[float], ys: list[float]) -> float:
    if len(xs) < 2:
        return 0.0
    return _pearson(_avg_ranks(xs), _avg_ranks(ys))


def _load_analytics_static(clean_dir: Path) -> dict[str, Any]:
    """Load read-only scatter, correlation, and BDM quality data from data/clean/."""
    feat_path = clean_dir / "outlet_features.csv"
    qual_path = clean_dir / "bdm_quality.csv"
    scatter: list[dict[str, Any]] = []
    raw_v: list[float] = []
    nb_v: list[float] = []
    vals: list[float] = []
    billed_raw_v: list[float] = []
    billed_nb_v: list[float] = []
    billed_vals: list[float] = []

    if feat_path.exists():
        with feat_path.open("r", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                v_raw = float(r.get("visits_raw_90d") or 0)
                v_nb = float(r.get("visits_nonburst_90d") or 0)
                tv = float(r.get("total_value_6m") or 0)
                raw_v.append(v_raw)
                nb_v.append(v_nb)
                vals.append(tv)
                if tv > 0:
                    billed_raw_v.append(v_raw)
                    billed_nb_v.append(v_nb)
                    billed_vals.append(tv)
                scatter.append({
                    "outlet_code": r["outlet_code"],
                    "outlet_name": r["outlet_name"],
                    "town": r["town"],
                    "type": r["type"],
                    "visits_raw_90d": int(v_raw),
                    "visits_nonburst_90d": int(v_nb),
                    "total_value_6m": int(round(tv)),
                    "burst_excluded": int(float(r.get("burst_visits_excluded") or 0)),
                })

    bdm_quality: list[dict[str, Any]] = []
    if qual_path.exists():
        with qual_path.open("r", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                bdm_quality.append({
                    "bdm_code": r["bdm_code"],
                    "bdm_name": r["bdm_name"],
                    "territory": r["territory"],
                    "visits_raw": int(r["visits_raw"]),
                    "burst_visits_off_terr": int(r["burst_visits_off_terr"]),
                    "visits_nonburst": int(r["visits_nonburst"]),
                    "visits_per_day_raw": float(r["visits_per_day_raw"]),
                    "top20_billed_outlets": int(r["top20_billed_outlets"]),
                    "top20_visited_ge4_pct": float(r["top20_visited_ge4_pct"]),
                    "exact_00_checkin_pct": float(r["exact_00_checkin_pct"]),
                    "blank_duration_pct": float(r["blank_duration_pct"]),
                    "closed_ge20m_pct": float(r["closed_ge20m_pct"]),
                    "dup_same_day_rows": int(r["dup_same_day_rows"]),
                })

    return {
        "scatter": scatter,
        "correlations": {
            "all_raw": {"n": len(vals), "pearson_r": _pearson(raw_v, vals), "spearman_rho": _spearman(raw_v, vals)},
            "all_nonburst": {"n": len(vals), "pearson_r": _pearson(nb_v, vals), "spearman_rho": _spearman(nb_v, vals)},
            "billed_raw": {"n": len(billed_vals), "pearson_r": _pearson(billed_raw_v, billed_vals), "spearman_rho": _spearman(billed_raw_v, billed_vals)},
            "billed_nonburst": {"n": len(billed_vals), "pearson_r": _pearson(billed_nb_v, billed_vals), "spearman_rho": _spearman(billed_nb_v, billed_vals)},
        },
        "bdm_quality": bdm_quality,
    }


def _build_talk_track(o: dict[str, Any], credit_label: str) -> dict[str, str]:
    """Derive 3 counter conversation prompts (say / ask / offer) from features & bucket."""
    bucket = (o.get("score_bucket") or "").strip()
    v_last = float(o.get("val_last_month") or 0.0)
    v_prev = float(o.get("val_prev_month") or 0.0)
    visits_90d = int(o.get("visits_nonburst_90d") or 0)
    days_ago = o.get("days_since_last_visit")
    last_lakh = f"Rs {v_last / 1e5:.1f}L" if v_last >= 1e5 else f"Rs {int(round(v_last)):,}"
    prev_lakh = f"Rs {v_prev / 1e5:.1f}L" if v_prev >= 1e5 else f"Rs {int(round(v_prev)):,}"
    gap_txt = f"{days_ago} days ago" if days_ago is not None else "no recent non-burst visit"

    if bucket == "sharp_drop":
        return {
            "say": f"Orders dropped from {prev_lakh} to {last_lakh} last month — wanted to check in first.",
            "ask": "Is stock movement slow, is a rival offering better margin/EMI, or was a model missing?",
            "offer": f"Confirm fast-moving SKU stock and review {credit_label} options for a recovery order.",
        }
    if bucket == "mild_drop":
        return {
            "say": f"Noticed a dip from {prev_lakh} to {last_lakh} vs the prior month.",
            "ask": "Which tier slowed down — entry, mid, or flagship?",
            "offer": "Share the current EMI / scheme sheet and line up a balanced restock order.",
        }
    if bucket in ("missed_last_month", "lapsed_2m_plus"):
        lm = o.get("last_billing_month") or "earlier"
        return {
            "say": f"We haven't billed since {lm} (last logged visit: {gap_txt}, old log (not verified)).",
            "ask": "What changed at the counter — footfall, price gap, or pending scheme settlement?",
            "offer": "Start with a small trial refill of 2–3 fast movers and fix a follow-up date.",
        }
    if bucket == "volatile_or_sliding":
        if v_prev > 0 and v_last / v_prev > 2.0:
            return {
                "say": f"Rebounded to {last_lakh} after {prev_lakh} the month before — what changed?",
                "ask": "Was this a one-off bulk order, festival demand, or regular walk-ins picking up?",
                "offer": "Check sell-through speed and plan a steady follow-up replenishment.",
            }
        return {
            "say": f"Billing has been up and down (latest {last_lakh}, {visits_90d} visit(s) in 90d, old log).",
            "ask": "Are certain weeks stronger (payday / festival / EMI)?",
            "offer": "Agree on a predictable replenishment cadence and stock-alert WhatsApp ping.",
        }
    if bucket == "steady_active":
        return {
            "say": f"Steady partner at {last_lakh} last month — thank you for the consistent run.",
            "ask": "Are any colours or storage variants running short ahead of weekend walk-ins?",
            "offer": "Lock next-order units early and flag any scheme/display support needed.",
        }
    return {
        "say": "No billing history on record in the last 6 months — here to introduce our lineup.",
        "ask": "Do you currently stock iPhones or handle customer requests on order?",
        "offer": f"Walk through starter units and confirm terms ({credit_label}).",
    }


def _compute_nearby_next(conn: Any, outlet: dict[str, Any], bdm_code: str, today: str, limit: int = 3) -> dict[str, Any]:
    """Return up to 3 high-priority unvisited outlets within NEARBY_NEXT_RADIUS_M (stored coords only)."""
    o_lat = outlet.get("latitude")
    o_lng = outlet.get("longitude")
    if o_lat is None or o_lng is None:
        return {
            "radius_m": NEARBY_NEXT_RADIUS_M,
            "has_coords": False,
            "note": f"No GPS coordinates stored for {outlet['outlet_code']} — cannot rank nearby outlets by distance.",
            "outlets": [],
        }
    done_codes = {
        r["outlet_code"]
        for r in conn.execute(
            "SELECT DISTINCT outlet_code FROM new_visits WHERE bdm_code=? AND visit_date=? AND outcome_status='completed'",
            (bdm_code, today),
        ).fetchall()
    }
    done_codes.add(outlet["outlet_code"])

    cands = conn.execute(
        """SELECT outlet_code, outlet_name, type, town, rank_in_bdm, priority_score, score_bucket, latitude, longitude
           FROM outlets
           WHERE assigned_bdm_code=? AND is_hidden_pair_secondary=0
             AND latitude IS NOT NULL AND longitude IS NOT NULL""",
        (bdm_code,),
    ).fetchall()
    found = []
    for c in cands:
        if c["outlet_code"] in done_codes:
            continue
        dm = haversine_m(float(o_lat), float(o_lng), float(c["latitude"]), float(c["longitude"]))
        if dm <= NEARBY_NEXT_RADIUS_M:
            found.append({
                "outlet_code": c["outlet_code"],
                "outlet_name": c["outlet_name"],
                "type": c["type"],
                "rank_in_bdm": c["rank_in_bdm"],
                "priority_score": float(c["priority_score"] or 0.0),
                "score_bucket": c["score_bucket"],
                "distance_m": round(dm, 1),
            })
    found.sort(key=lambda x: (-x["priority_score"], x["distance_m"]))
    return {
        "radius_m": NEARBY_NEXT_RADIUS_M,
        "has_coords": True,
        "note": "" if found else f"No unvisited outlets found within {int(NEARBY_NEXT_RADIUS_M)} m using stored coordinates.",
        "outlets": found[:limit],
    }


def _extract_help_committed(checklist_json: str) -> str:
    """Extract a concrete promise from a saved visit's help_committed item."""
    try:
        data = json.loads(checklist_json or "{}")
    except Exception:
        return ""
    hc = data.get("help_committed")
    if isinstance(hc, dict):
        choice = str(hc.get("choice") or "").strip()
        note = str(hc.get("note") or "").strip()
        if choice.lower() == "none needed" and not note:
            return ""
        if choice and note:
            return f"{choice} — {note}"
        return choice or note
    if isinstance(hc, str):
        s = hc.strip()
        return "" if s.lower() == "none needed" else s
    return ""


class VisitCreatePayload(BaseModel):
    client_visit_id: str = Field(..., min_length=6, max_length=120)
    bdm_code: str = Field(..., min_length=2, max_length=20)
    outlet_code: str = Field(..., min_length=2, max_length=20)
    started_at: str
    saved_at: str
    outcome_status: Literal["completed", "shop_closed", "owner_unavailable"] = "completed"
    user_lat: float | None = None
    user_lng: float | None = None
    gps_accuracy_m: float | None = None
    gps_error: str | None = None
    confirmed_outlet_ref: str | None = None
    checklist: dict[str, Any] = Field(default_factory=dict)
    collected_amount_rs: int | None = Field(default=None, ge=0)
    next_order_units: int | None = Field(default=None, ge=0)
    next_order_tier: str | None = None
    last_promise_text: str | None = None
    last_promise_status: Literal["", "Done", "Partly", "Not yet", "N/A"] = ""
    saved_offline: bool = False


def create_app(db_path: Path = DB_PATH, as_of_date: str = DEFAULT_AS_OF_DATE) -> FastAPI:
    @asynccontextmanager
    async def lifespan(_: FastAPI):
        if CLEAN_DIR.exists() and (CLEAN_DIR / "outlets_clean.csv").exists():
            seed_db(db_path=db_path, clean_dir=CLEAN_DIR, as_of_date=as_of_date)
        elif db_path.exists():
            c = get_conn(db_path)
            try:
                ensure_migrations(c)
            finally:
                c.close()
        yield

    application = FastAPI(title="The Counter Conversation", version="1.3.0", lifespan=lifespan)
    broadcaster = EventBroadcaster()
    demo_replay = DemoReplayController(broadcaster)
    application.state.broadcaster = broadcaster
    application.state.demo_replay = demo_replay
    analytics_store = AnalyticsStore(CLEAN_DIR)

    def db() -> Any:
        return get_conn(db_path)

    def get_as_of(conn: Any) -> str:
        row = conn.execute("SELECT value FROM meta WHERE key='as_of_date'").fetchone()
        return row["value"] if row else as_of_date

    @application.get("/api/health")
    def health() -> dict[str, Any]:
        conn = db()
        try:
            aod = get_as_of(conn)
            outlets_n = conn.execute("SELECT COUNT(*) FROM outlets").fetchone()[0]
            rank_n = conn.execute("SELECT COUNT(*) FROM outlets WHERE is_hidden_pair_secondary=0").fetchone()[0]
            new_v = conn.execute("SELECT COUNT(*) FROM new_visits").fetchone()[0]
            beat_val = conn.execute(
                "SELECT COALESCE(SUM(total_value_6m), 0) FROM outlets WHERE is_hidden_pair_secondary=0"
            ).fetchone()[0]
            return {
                "status": "ok",
                "as_of_date": aod,
                "outlets": outlets_n,
                "ranking_entries": rank_n,
                "total_beat_value_6m": int(round(beat_val)),
                "new_visits": new_v,
                "default_beat_limit": DEFAULT_BEAT_LIMIT,
                "gps_constants": {
                    "verified_radius_m": GPS_VERIFIED_RADIUS_M,
                    "max_radius_m": GPS_MAX_RADIUS_M,
                    "max_accuracy_m": GPS_MAX_ACCURACY_M,
                },
            }
        finally:
            conn.close()

    @application.get("/api/bdms")
    def list_bdms() -> dict[str, Any]:
        conn = db()
        try:
            today = datetime.now().strftime("%Y-%m-%d")
            aod = get_as_of(conn)
            rows = conn.execute("SELECT * FROM bdms ORDER BY bdm_code").fetchall()
            out = []
            for b in rows:
                bc = b["bdm_code"]
                total_entries = conn.execute(
                    "SELECT COUNT(*) FROM outlets WHERE assigned_bdm_code=? AND is_hidden_pair_secondary=0",
                    (bc,),
                ).fetchone()[0]
                done_today = conn.execute(
                    "SELECT COUNT(DISTINCT outlet_code) FROM new_visits WHERE bdm_code=? AND visit_date=? AND outcome_status='completed'",
                    (bc, today),
                ).fetchone()[0]
                revisit_today = conn.execute(
                    "SELECT COUNT(DISTINCT outlet_code) FROM new_visits WHERE bdm_code=? AND visit_date=? AND outcome_status IN ('shop_closed','owner_unavailable') AND outlet_code NOT IN (SELECT outlet_code FROM new_visits WHERE bdm_code=? AND visit_date=? AND outcome_status='completed')",
                    (bc, today, bc, today),
                ).fetchone()[0]
                out.append({
                    "bdm_code": bc,
                    "bdm_name": b["bdm_name"],
                    "territory": b["territory"],
                    "phone_clean": b["phone_clean"],
                    "phone_flag": b["phone_flag"],
                    "total_beat_entries": total_entries,
                    "done_today": done_today,
                    "revisit_today": revisit_today,
                })
            return {"as_of_date": aod, "default_beat_limit": DEFAULT_BEAT_LIMIT, "bdms": out}
        finally:
            conn.close()

    @application.get("/api/bdms/{bdm_code}/beat")
    def get_beat(
        bdm_code: str,
        limit: int = Query(default=DEFAULT_BEAT_LIMIT, ge=1, le=200),
        include_all: bool = Query(default=False),
        q: str = Query(default=""),
        date: str = Query(default=""),
        filter_by: str = Query(default="all", alias="filter"),
    ) -> dict[str, Any]:
        conn = db()
        try:
            bdm = conn.execute("SELECT * FROM bdms WHERE bdm_code=?", (bdm_code,)).fetchone()
            if not bdm:
                raise HTTPException(status_code=404, detail=f"Unknown BDM code: {bdm_code}")

            aod = get_as_of(conn)
            today = date.strip() if date.strip() else datetime.now().strftime("%Y-%m-%d")

            # Today's visits for Done/Revisit badges + day tally strip
            v_today = conn.execute(
                """SELECT outlet_code, outcome_status, checkin_status, saved_at,
                          COALESCE(collected_amount_rs, 0) AS collected_amount_rs,
                          COALESCE(next_order_units, 0) AS next_order_units
                   FROM new_visits
                   WHERE bdm_code=? AND visit_date=?
                   ORDER BY saved_at ASC""",
                (bdm_code, today),
            ).fetchall()
            status_map: dict[str, dict[str, str]] = {}
            tally_done = 0
            tally_attempts = 0
            tally_collected = 0
            tally_units = 0
            for vr in v_today:
                if vr["outcome_status"] == "completed":
                    tally_done += 1
                else:
                    tally_attempts += 1
                tally_collected += int(vr["collected_amount_rs"])
                tally_units += int(vr["next_order_units"])

                oc = vr["outlet_code"]
                prev = status_map.get(oc)
                # Once completed today, keep completed; otherwise Revisit stays active
                if prev and prev["outcome_status"] == "completed":
                    continue
                status_map[oc] = {
                    "outcome_status": vr["outcome_status"],
                    "badge": "Done" if vr["outcome_status"] == "completed" else "Revisit",
                    "checkin_status": vr["checkin_status"],
                }

            all_rows = conn.execute(
                """SELECT * FROM outlets
                   WHERE assigned_bdm_code=? AND is_hidden_pair_secondary=0
                   ORDER BY rank_in_bdm ASC""",
                (bdm_code,),
            ).fetchall()
            total_in_territory = len(all_rows)

            q_clean = q.strip().lower()
            f_clean = (filter_by or "all").strip().lower()
            if f_clean not in ("all", "slipping", "revisit", "duplicates"):
                f_clean = "all"

            filtered = all_rows
            if q_clean:
                filtered = [
                    r for r in filtered
                    if q_clean in r["outlet_name"].lower()
                    or q_clean in r["outlet_code"].lower()
                    or q_clean in (r["paired_outlet_code"] or "").lower()
                    or q_clean in r["type"].lower()
                ]
            if f_clean == "slipping":
                filtered = [r for r in filtered if (r["score_bucket"] or "") in SLIPPING_BUCKETS]
            elif f_clean == "revisit":
                filtered = [
                    r for r in filtered
                    if status_map.get(r["outlet_code"], {}).get("badge") == "Revisit"
                ]
            elif f_clean == "duplicates":
                filtered = [r for r in filtered if is_outlet_inherently_ambiguous(dict(r))]

            if q_clean or f_clean != "all" or include_all:
                selected = filtered
            else:
                selected = filtered[:limit]

            done_distinct = sum(1 for v in status_map.values() if v["badge"] == "Done")
            revisit_distinct = sum(1 for v in status_map.values() if v["badge"] == "Revisit")

            items = []
            for r in selected:
                oc = r["outlet_code"]
                td = status_map.get(oc)
                items.append({
                    "outlet_code": oc,
                    "outlet_name": r["outlet_name"],
                    "outlet_name_missing": bool(r["outlet_name_missing"]),
                    "type": r["type"],
                    "town": r["town"],
                    "rank_in_bdm": r["rank_in_bdm"],
                    "priority_score": r["priority_score"],
                    "score_bucket": r["score_bucket"],
                    "value_at_stake": r["value_at_stake"],
                    "lapse_risk": r["lapse_risk"],
                    "neglect_factor": r["neglect_factor"],
                    "counter_reason": r["counter_reason"],
                    "total_value_6m": r["total_value_6m"],
                    "val_last_month": r["val_last_month"],
                    "val_prev_month": r["val_prev_month"],
                    "paired_outlet_code": r["paired_outlet_code"],
                    "pair_display_note": r["pair_display_note"],
                    "is_ambiguous_listing": is_outlet_inherently_ambiguous(dict(r)),
                    "coords_flag": r["coords_flag"],
                    "today_status": td["badge"] if td else None,
                    "today_outcome": td["outcome_status"] if td else None,
                    "today_checkin_status": td["checkin_status"] if td else None,
                })

            # Follow-ups due: latest app-saved promise status per outlet marked Partly or Not yet
            fu_rows = conn.execute(
                """SELECT v.outlet_code, o.outlet_name, v.last_promise_text, v.last_promise_status, v.visit_date, v.saved_at
                   FROM new_visits v
                   JOIN outlets o ON o.outlet_code = v.outlet_code
                   WHERE v.bdm_code=? AND v.last_promise_status != ''
                   ORDER BY v.saved_at DESC, v.created_at DESC""",
                (bdm_code,),
            ).fetchall()
            latest_promise_by_outlet: dict[str, dict[str, Any]] = {}
            for fr in fu_rows:
                oc_f = fr["outlet_code"]
                if oc_f in latest_promise_by_outlet:
                    continue
                latest_promise_by_outlet[oc_f] = dict(fr)
            follow_ups_due = [
                {
                    "outlet_code": v["outlet_code"],
                    "outlet_name": v["outlet_name"],
                    "promise_text": v["last_promise_text"] or "Prior promise",
                    "status": v["last_promise_status"],
                    "saved_date": v["visit_date"],
                }
                for v in latest_promise_by_outlet.values()
                if v["last_promise_status"] in ("Partly", "Not yet")
            ]

            return {
                "as_of_date": aod,
                "bdm": {
                    "bdm_code": bdm["bdm_code"],
                    "bdm_name": bdm["bdm_name"],
                    "territory": bdm["territory"],
                },
                "default_beat_limit": DEFAULT_BEAT_LIMIT,
                "total_in_territory": total_in_territory,
                "showing_count": len(items),
                "include_all": include_all or bool(q_clean) or f_clean != "all",
                "filter": f_clean,
                "follow_ups_due": follow_ups_due,
                "beat_progress": {
                    "done_distinct": done_distinct,
                    "revisit_distinct": revisit_distinct,
                    "target": min(DEFAULT_BEAT_LIMIT, total_in_territory),
                },
                "day_tally": {
                    "date": today,
                    "done": tally_done,
                    "attempts": tally_attempts,
                    "collected_rs": tally_collected,
                    "next_order_units": tally_units,
                },
                "outlets": items,
            }
        finally:
            conn.close()

    @application.get("/api/outlets/{outlet_code}/brief")
    def get_outlet_brief(outlet_code: str) -> dict[str, Any]:
        conn = db()
        try:
            row = conn.execute("SELECT * FROM outlets WHERE outlet_code=?", (outlet_code,)).fetchone()
            if not row:
                raise HTTPException(status_code=404, detail=f"Unknown outlet code: {outlet_code}")
            o = dict(row)
            aod = get_as_of(conn)
            months = _prev_months(aod, 6)

            # Collect partner & nearby <=50m listings for 2-button BDM-declared confirmation
            partner_codes: set[str] = set()
            if o["paired_outlet_code"]:
                partner_codes.add(o["paired_outlet_code"])
            if o["neighbour_codes_50m"]:
                for c in o["neighbour_codes_50m"].split(";"):
                    if c.strip():
                        partner_codes.add(c.strip())
            partner_codes.discard(outlet_code)

            nearby_options = []
            partner_summary = None
            has_self_coords = o["latitude"] is not None and o["longitude"] is not None
            map_neighbours: list[dict[str, Any]] = []
            for pc in sorted(partner_codes):
                pr = conn.execute("SELECT * FROM outlets WHERE outlet_code=?", (pc,)).fetchone()
                if pr:
                    pdict = dict(pr)
                    rel = "paired_duplicate" if pc == o["paired_outlet_code"] else "nearby_50m"
                    has_p_coords = pdict["latitude"] is not None and pdict["longitude"] is not None
                    dist_m: float | None = None
                    dx_m: float | None = None
                    dy_m: float | None = None
                    if has_self_coords and has_p_coords:
                        dist_m = round(
                            haversine_m(float(o["latitude"]), float(o["longitude"]), float(pdict["latitude"]), float(pdict["longitude"])),
                            1,
                        )
                        lat_rad = math.radians(float(o["latitude"]))
                        dx_m = round((float(pdict["longitude"]) - float(o["longitude"])) * 111320.0 * math.cos(lat_rad), 1)
                        dy_m = round((float(pdict["latitude"]) - float(o["latitude"])) * 110540.0, 1)
                    opt = {
                        "outlet_code": pdict["outlet_code"],
                        "outlet_name": pdict["outlet_name"],
                        "town": pdict["town"],
                        "total_value_6m": pdict["total_value_6m_single_code"],
                        "relation": rel,
                        "distance_m": dist_m,
                        "has_coords": has_p_coords,
                    }
                    nearby_options.append(opt)
                    map_neighbours.append({
                        "outlet_code": pdict["outlet_code"],
                        "outlet_name": pdict["outlet_name"],
                        "relation": rel,
                        "coords_flag": pdict["coords_flag"],
                        "has_coords": has_p_coords,
                        "latitude": pdict["latitude"],
                        "longitude": pdict["longitude"],
                        "distance_m": dist_m,
                        "dx_m": dx_m,
                        "dy_m": dy_m,
                    })
                    if pc == o["paired_outlet_code"]:
                        partner_summary = opt

            # Also check any coordinate neighbours within NEIGHBOUR_RADIUS_M not already listed
            if has_self_coords:
                cand_rows = conn.execute(
                    "SELECT outlet_code, outlet_name, coords_flag, latitude, longitude FROM outlets WHERE outlet_code != ? AND latitude IS NOT NULL AND longitude IS NOT NULL",
                    (outlet_code,),
                ).fetchall()
                existing_codes = {n["outlet_code"] for n in map_neighbours}
                lat_rad = math.radians(float(o["latitude"]))
                for cr in cand_rows:
                    if cr["outlet_code"] in existing_codes:
                        continue
                    d_m = haversine_m(float(o["latitude"]), float(o["longitude"]), float(cr["latitude"]), float(cr["longitude"]))
                    if d_m <= NEIGHBOUR_RADIUS_M:
                        map_neighbours.append({
                            "outlet_code": cr["outlet_code"],
                            "outlet_name": cr["outlet_name"],
                            "relation": "nearby_50m",
                            "coords_flag": cr["coords_flag"],
                            "has_coords": True,
                            "latitude": cr["latitude"],
                            "longitude": cr["longitude"],
                            "distance_m": round(d_m, 1),
                            "dx_m": round((float(cr["longitude"]) - float(o["longitude"])) * 111320.0 * math.cos(lat_rad), 1),
                            "dy_m": round((float(cr["latitude"]) - float(o["latitude"])) * 110540.0, 1),
                        })

            neighbour_map = {
                "radius_m": NEIGHBOUR_RADIUS_M,
                "has_coords": has_self_coords,
                "coords_flag": o["coords_flag"],
                "self": {
                    "outlet_code": o["outlet_code"],
                    "outlet_name": o["outlet_name"],
                    "latitude": o["latitude"],
                    "longitude": o["longitude"],
                },
                "neighbours": map_neighbours,
            }

            # Monthly 6-mo billing (combine paired code ONLY when both are folded duplicate)
            bill_codes = [outlet_code]
            if o["paired_outlet_code"] and not o["is_hidden_pair_secondary"]:
                bill_codes.append(o["paired_outlet_code"])
            placeholders = ",".join("?" for _ in bill_codes)
            b_rows = conn.execute(
                f"SELECT month, SUM(units) as units, SUM(value) as value FROM billing_monthly WHERE outlet_code IN ({placeholders}) GROUP BY month",
                bill_codes,
            ).fetchall()
            b_map = {br["month"]: (int(br["units"]), int(br["value"])) for br in b_rows}
            billing_6m = [
                {"month": m, "units": b_map.get(m, (0, 0))[0], "value": b_map.get(m, (0, 0))[1]}
                for m in months
            ]

            # Latest non-burst historical visit (plus raw latest fallback)
            lv = conn.execute(
                """SELECT * FROM historical_visits
                   WHERE outlet_code=? AND is_off_territory_burst=0
                   ORDER BY visit_date_clean DESC, check_in_clean DESC, visit_id DESC LIMIT 1""",
                (outlet_code,),
            ).fetchone()
            last_visit = None
            if lv:
                last_visit = {
                    "visit_id": lv["visit_id"],
                    "visit_date": lv["visit_date_clean"],
                    "visit_date_ambiguous": bool(lv["visit_date_ambiguous"]),
                    "purpose": lv["purpose_clean"] or "Not recorded",
                    "remarks": lv["remarks_clean"] or "No remarks",
                    "duration_mins": lv["duration_mins_clean"],
                    "duration_missing": bool(lv["duration_missing"]),
                    "is_closed_or_unavailable": bool(lv["is_closed_or_unavailable"]),
                }

            cred_label = _credit_label(o["credit_days_clean"], o["credit_days_flag"])
            ambiguous = is_outlet_inherently_ambiguous(o)
            confirm_choices = []
            if ambiguous:
                confirm_choices.append({
                    "outlet_code": o["outlet_code"],
                    "outlet_name": o["outlet_name"],
                    "ref": f"{o['outlet_code']} — {o['outlet_name']}",
                })
                for opt in nearby_options:
                    confirm_choices.append({
                        "outlet_code": opt["outlet_code"],
                        "outlet_name": opt["outlet_name"],
                        "ref": f"{opt['outlet_code']} — {opt['outlet_name']}",
                    })

            # Saved visits today for this outlet
            today = datetime.now().strftime("%Y-%m-%d")
            today_visits = [
                dict(r)
                for r in conn.execute(
                    "SELECT client_visit_id, outcome_status, checkin_status, duration_seconds, saved_at, confirmation_source FROM new_visits WHERE outlet_code=? AND visit_date=? ORDER BY saved_at DESC",
                    (outlet_code, today),
                ).fetchall()
            ]

            # Latest app-saved promise carried forward (NEVER invented from old log)
            app_rows = conn.execute(
                """SELECT client_visit_id, visit_date, saved_at, checklist_json
                   FROM new_visits
                   WHERE outlet_code=? AND outcome_status='completed'
                   ORDER BY saved_at DESC, created_at DESC LIMIT 20""",
                (outlet_code,),
            ).fetchall()
            last_promise = None
            for ar in app_rows:
                ptxt = _extract_help_committed(ar["checklist_json"])
                if ptxt:
                    last_promise = {
                        "text": ptxt,
                        "saved_date": ar["visit_date"],
                        "visit_id": ar["client_visit_id"],
                        "source": "app_visit",
                    }
                    break

            return {
                "as_of_date": aod,
                "outlet": {
                    "outlet_code": o["outlet_code"],
                    "outlet_name": o["outlet_name"],
                    "outlet_name_missing": bool(o["outlet_name_missing"]),
                    "type": o["type"],
                    "town": o["town"],
                    "assigned_bdm_code": o["assigned_bdm_code"],
                    "owner_name": o["owner_name"] or "Not recorded",
                    "phone_clean": o["phone_clean"] or "",
                    "phone_raw": o["phone_raw"] or "",
                    "phone_flag": o["phone_flag"] or "missing",
                    "credit_days_clean": o["credit_days_clean"],
                    "credit_days_flag": o["credit_days_flag"],
                    "credit_label": cred_label,
                    "latitude": o["latitude"],
                    "longitude": o["longitude"],
                    "coords_flag": o["coords_flag"],
                    "status_clean": o["status_clean"] or "(blank)",
                    "status_billing_mismatch": bool(o["status_billing_mismatch"]),
                    "rank_in_bdm": o["rank_in_bdm"],
                    "priority_score": o["priority_score"],
                    "score_bucket": o["score_bucket"],
                    "value_at_stake": o["value_at_stake"],
                    "lapse_risk": o["lapse_risk"],
                    "neglect_factor": o["neglect_factor"],
                    "counter_reason": o["counter_reason"],
                    "total_value_6m": o["total_value_6m"],
                    "total_value_6m_single_code": o["total_value_6m_single_code"],
                    "val_last_month": o["val_last_month"],
                    "val_prev_month": o["val_prev_month"],
                    "mom_pct_change": o["mom_pct_change"],
                    "visits_nonburst_90d": o["visits_nonburst_90d"],
                    "days_since_last_visit": o["days_since_last_visit"],
                    "pair_display_note": o["pair_display_note"],
                    "paired_outlet_code": o["paired_outlet_code"],
                    "duplicate_pair_rule": o["duplicate_pair_rule"],
                    "is_ambiguous_listing": ambiguous,
                },
                "billing_6m": billing_6m,
                "score_breakdown": {
                    "value_at_stake": round(float(o["value_at_stake"] or 0.0), 3),
                    "lapse_risk": round(float(o["lapse_risk"] or 0.0), 3),
                    "neglect_factor": round(float(o["neglect_factor"] or 0.0), 3),
                    "priority_score": round(float(o["priority_score"] or 0.0), 1),
                    "formula": "100 × value_at_stake × lapse_risk × neglect_factor",
                },
                "neighbour_map": neighbour_map,
                "partner_summary": partner_summary,
                "confirm_choices": confirm_choices,
                "last_promise": last_promise,
                "talk_track": _build_talk_track(o, cred_label),
                "last_visit": last_visit,
                "checklist": get_checklist_for_type(o["type"], o["outlet_code"], cred_label),
                "today_visits": today_visits,
                "gps_constants": {
                    "verified_radius_m": GPS_VERIFIED_RADIUS_M,
                    "max_radius_m": GPS_MAX_RADIUS_M,
                    "max_accuracy_m": GPS_MAX_ACCURACY_M,
                },
            }
        finally:
            conn.close()

    @application.post("/api/visits")
    def create_visit(payload: VisitCreatePayload) -> dict[str, Any]:
        if len(payload.checklist) > MAX_CHECKLIST_ITEMS:
            raise HTTPException(
                status_code=400,
                detail=f"Checklist cannot exceed {MAX_CHECKLIST_ITEMS} items.",
            )

        conn = db()
        try:
            # Idempotent offline retry: if client_visit_id already saved, return existing row
            existing = conn.execute(
                "SELECT * FROM new_visits WHERE client_visit_id=?",
                (payload.client_visit_id,),
            ).fetchone()
            if existing:
                return {"duplicate_ignored": True, "visit": dict(existing)}

            bdm = conn.execute("SELECT * FROM bdms WHERE bdm_code=?", (payload.bdm_code,)).fetchone()
            if not bdm:
                raise HTTPException(status_code=404, detail=f"Unknown BDM code: {payload.bdm_code}")
            row = conn.execute("SELECT * FROM outlets WHERE outlet_code=?", (payload.outlet_code,)).fetchone()
            if not row:
                raise HTTPException(status_code=404, detail=f"Unknown outlet code: {payload.outlet_code}")
            o = dict(row)

            # Recompute duration server-side from timestamps (never typed!)
            try:
                started = _parse_iso(payload.started_at)
                saved = _parse_iso(payload.saved_at)
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=f"Invalid timestamp: {exc}") from exc
            duration_seconds = max(0, int(round((saved - started).total_seconds())))

            # Fetch nearby outlets for server-side check-in evaluation
            nb_rows = conn.execute(
                "SELECT outlet_code, outlet_name, latitude, longitude FROM outlets WHERE outlet_code != ? AND latitude IS NOT NULL AND longitude IS NOT NULL",
                (payload.outlet_code,),
            ).fetchall()
            neighbours = [dict(r) for r in nb_rows]

            checkin = evaluate_checkin(
                outlet=o,
                neighbours=neighbours,
                user_lat=payload.user_lat,
                user_lng=payload.user_lng,
                gps_accuracy_m=payload.gps_accuracy_m,
                gps_error=payload.gps_error,
                confirmed_outlet_ref=payload.confirmed_outlet_ref,
            )

            # Require 2-button Outlet Name/Code confirmation when location_ambiguous
            if checkin["requires_declaration"] and not (payload.confirmed_outlet_ref or "").strip():
                raise HTTPException(
                    status_code=400,
                    detail="This listing is location_ambiguous. Tap one of the outlet name buttons to confirm (saved as BDM-declared).",
                )

            aod = get_as_of(conn)
            visit_date = saved.astimezone().strftime("%Y-%m-%d")
            now_iso = datetime.now(timezone.utc).isoformat()
            checklist_str = json.dumps(payload.checklist, ensure_ascii=False)

            with conn:
                conn.execute(
                    """INSERT INTO new_visits (
                        client_visit_id, bdm_code, outlet_code, outlet_type, visit_date,
                        started_at, saved_at, duration_seconds, outcome_status,
                        checkin_status, checkin_reason, distance_m, gps_accuracy_m,
                        user_lat, user_lng, confirmed_outlet_ref, confirmation_source,
                        checklist_json, collected_amount_rs, next_order_units, next_order_tier,
                        last_promise_text, last_promise_status,
                        saved_offline, as_of_date_context, created_at
                    ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (
                        payload.client_visit_id,
                        payload.bdm_code,
                        payload.outlet_code,
                        o["type"],
                        visit_date,
                        payload.started_at,
                        payload.saved_at,
                        duration_seconds,
                        payload.outcome_status,
                        checkin["checkin_status"],
                        checkin["checkin_reason"],
                        checkin["distance_m"],
                        checkin["gps_accuracy_m"],
                        payload.user_lat,
                        payload.user_lng,
                        (payload.confirmed_outlet_ref or "").strip(),
                        checkin["confirmation_source"],
                        checklist_str,
                        payload.collected_amount_rs,
                        payload.next_order_units,
                        (payload.next_order_tier or "").strip(),
                        (payload.last_promise_text or "").strip(),
                        payload.last_promise_status,
                        1 if payload.saved_offline else 0,
                        aod,
                        now_iso,
                    ),
                )

            saved_row = conn.execute(
                "SELECT * FROM new_visits WHERE client_visit_id=?",
                (payload.client_visit_id,),
            ).fetchone()
            saved_dict = dict(saved_row)
            broadcaster.publish(
                "visit_saved",
                {
                    "client_visit_id": saved_dict["client_visit_id"],
                    "bdm_code": saved_dict["bdm_code"],
                    "bdm_name": bdm["bdm_name"],
                    "territory": bdm["territory"],
                    "outlet_code": saved_dict["outlet_code"],
                    "outlet_name": o["outlet_name"],
                    "outlet_type": saved_dict["outlet_type"],
                    "visit_date": saved_dict["visit_date"],
                    "outcome_status": saved_dict["outcome_status"],
                    "checkin_status": saved_dict["checkin_status"],
                    "confirmation_source": saved_dict["confirmation_source"] or "",
                    "duration_seconds": saved_dict["duration_seconds"],
                    "saved_at": saved_dict["saved_at"],
                    "promise_status": saved_dict["last_promise_status"] or "",
                    "collected_amount_rs": saved_dict["collected_amount_rs"],
                    "next_order_units": saved_dict["next_order_units"],
                    "saved_offline": bool(saved_dict["saved_offline"]),
                },
            )
            nearby_next = _compute_nearby_next(conn, o, payload.bdm_code, visit_date, limit=3)
            return {"duplicate_ignored": False, "visit": saved_dict, "nearby_next": nearby_next}
        finally:
            conn.close()

    @application.get("/api/events")
    async def sse_events(request: Request) -> StreamingResponse:
        sub = broadcaster.subscribe()
        _, queue = sub

        async def event_stream():
            try:
                yield "retry: 3000\n" + format_sse(
                    "connected",
                    {"mode": "sse", "single_process": True, "subscribers": broadcaster.subscriber_count()},
                )
                while True:
                    if await request.is_disconnected():
                        break
                    try:
                        msg = await asyncio.wait_for(queue.get(), timeout=15.0)
                        yield format_sse(msg["event"], msg["data"])
                    except asyncio.TimeoutError:
                        yield ": ping\n\n"
            finally:
                broadcaster.unsubscribe(sub)

        return StreamingResponse(
            event_stream(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            },
        )

    @application.get("/api/outlets/{outlet_code}/nearby-next")
    def get_nearby_next(outlet_code: str, bdm_code: str = Query(default=""), date: str = Query(default="")) -> dict[str, Any]:
        conn = db()
        try:
            row = conn.execute("SELECT * FROM outlets WHERE outlet_code=?", (outlet_code,)).fetchone()
            if not row:
                raise HTTPException(status_code=404, detail=f"Unknown outlet code: {outlet_code}")
            o = dict(row)
            bc = bdm_code.strip() or o["assigned_bdm_code"]
            today = date.strip() if date.strip() else datetime.now().strftime("%Y-%m-%d")
            return _compute_nearby_next(conn, o, bc, today, limit=3)
        finally:
            conn.close()

    @application.post("/api/live-board/demo/start")
    async def demo_start() -> dict[str, Any]:
        return await demo_replay.start()

    @application.post("/api/live-board/demo/stop")
    async def demo_stop() -> dict[str, Any]:
        return await demo_replay.stop()

    @application.get("/api/live-board/demo/status")
    def demo_status() -> dict[str, Any]:
        return demo_replay.status()

    @application.get("/api/live-board")
    def get_live_board(
        date: str = Query(default=""),
        bdm: str = Query(default=""),
        status: str = Query(default=""),
    ) -> dict[str, Any]:
        """Read-only Live Board snapshot (no login). Device-date scoped, same as BDM tally."""
        conn = db()
        try:
            aod = get_as_of(conn)
            target_date = date.strip() if date.strip() else datetime.now().strftime("%Y-%m-%d")
            bdm_rows = conn.execute(
                "SELECT bdm_code, bdm_name, territory FROM bdms ORDER BY bdm_code"
            ).fetchall()
            all_today = conn.execute(
                """SELECT v.client_visit_id, v.bdm_code, b.bdm_name, b.territory,
                          v.outlet_code, o.outlet_name, v.outlet_type,
                          v.visit_date, v.saved_at, v.duration_seconds,
                          v.outcome_status, v.checkin_status, v.confirmation_source,
                          v.last_promise_status, v.collected_amount_rs, v.next_order_units,
                          v.saved_offline
                   FROM new_visits v
                   JOIN bdms b ON b.bdm_code = v.bdm_code
                   JOIN outlets o ON o.outlet_code = v.outlet_code
                   WHERE v.visit_date=?
                   ORDER BY v.saved_at DESC, v.created_at DESC""",
                (target_date,),
            ).fetchall()

            bdm_filter = bdm.strip()
            status_filter = status.strip().lower()
            rows_filtered = []
            for r in all_today:
                d = dict(r)
                if bdm_filter and d["bdm_code"] != bdm_filter:
                    continue
                if status_filter:
                    if status_filter in ("verified", "location_ambiguous", "unverifiable"):
                        if d["checkin_status"] != status_filter:
                            continue
                    elif status_filter == "completed":
                        if d["outcome_status"] != "completed":
                            continue
                    elif status_filter == "revisit":
                        if d["outcome_status"] == "completed":
                            continue
                d["promise_status"] = d.pop("last_promise_status") or ""
                d["saved_offline"] = bool(d["saved_offline"])
                rows_filtered.append(d)

            counts = {
                "total": len(rows_filtered),
                "verified": sum(1 for x in rows_filtered if x["checkin_status"] == "verified"),
                "location_ambiguous": sum(1 for x in rows_filtered if x["checkin_status"] == "location_ambiguous"),
                "unverifiable": sum(1 for x in rows_filtered if x["checkin_status"] == "unverifiable"),
                "completed": sum(1 for x in rows_filtered if x["outcome_status"] == "completed"),
                "attempts": sum(1 for x in rows_filtered if x["outcome_status"] != "completed"),
                "collected_rs": sum(int(x["collected_amount_rs"] or 0) for x in rows_filtered),
                "next_order_units": sum(int(x["next_order_units"] or 0) for x in rows_filtered),
            }

            return {
                "as_of_date": aod,
                "date": target_date,
                "read_only": True,
                "auth_required": False,
                "single_process_sse": True,
                "filters": {"bdm": bdm_filter, "status": status_filter},
                "bdms": [dict(x) for x in bdm_rows],
                "counts": counts,
                "visits": rows_filtered,
            }
        finally:
            conn.close()

    @application.get("/api/analytics")
    def get_analytics() -> dict[str, Any]:
        """Read-only analytics payload using existing data/clean outputs + app-saved visits."""
        static_data = _load_analytics_static(CLEAN_DIR)
        conn = db()
        try:
            aod = get_as_of(conn)
            total_app_visits = conn.execute("SELECT COUNT(*) FROM new_visits").fetchone()[0]
            promise_rows = conn.execute(
                """SELECT COALESCE(NULLIF(TRIM(last_promise_status), ''), '(none)') AS st, COUNT(*) AS cnt
                   FROM new_visits GROUP BY st"""
            ).fetchall()
            promise_map = {r["st"]: int(r["cnt"]) for r in promise_rows}
            promise_counts = [
                {"status": s, "count": promise_map.get(s, 0)}
                for s in ("Done", "Partly", "Not yet", "N/A")
            ]

            checkin_rows = conn.execute(
                "SELECT checkin_status, COUNT(*) AS cnt FROM new_visits GROUP BY checkin_status"
            ).fetchall()
            checkin_map = {r["checkin_status"]: int(r["cnt"]) for r in checkin_rows}
            checkin_counts = [
                {"status": s, "count": checkin_map.get(s, 0)}
                for s in ("verified", "location_ambiguous", "unverifiable")
            ]

            return {
                "as_of_date": aod,
                "read_only": True,
                "auth_required": False,
                "scatter": static_data["scatter"],
                "correlations": static_data["correlations"],
                "bdm_quality": static_data["bdm_quality"],
                "app_visits_summary": {
                    "total_visits": int(total_app_visits),
                    "promise_counts": promise_counts,
                    "promise_not_recorded": int(promise_map.get("(none)", 0)),
                    "checkin_counts": checkin_counts,
                },
                "sources": {
                    "scatter": "data/clean/outlet_features.csv + billing_clean.csv (old log (not verified) for visits)",
                    "bdm_quality": "data/clean/bdm_quality.csv (old log (not verified))",
                    "app_visits": "SQLite new_visits (app-saved visits only)",
                },
            }
        finally:
            conn.close()

    @application.get("/api/analytics/overview")
    def analytics_overview(
        town: str = Query(default=""),
        type: str = Query(default=""),
        bdm: str = Query(default=""),
        from_month: str = Query(default=""),
        to_month: str = Query(default=""),
    ) -> dict[str, Any]:
        return analytics_store.overview(town=town, otype=type, bdm=bdm, from_month=from_month, to_month=to_month)

    @application.get("/api/analytics/outlets")
    def analytics_outlets(
        town: str = Query(default=""),
        type: str = Query(default=""),
        bdm: str = Query(default=""),
        from_month: str = Query(default=""),
        to_month: str = Query(default=""),
    ) -> dict[str, Any]:
        return analytics_store.outlets_tab(town=town, otype=type, bdm=bdm, from_month=from_month, to_month=to_month)

    @application.get("/api/analytics/bdms")
    def analytics_bdms(
        town: str = Query(default=""),
        type: str = Query(default=""),
        bdm: str = Query(default=""),
        from_month: str = Query(default=""),
        to_month: str = Query(default=""),
    ) -> dict[str, Any]:
        return analytics_store.bdms_tab(town=town, otype=type, bdm=bdm, from_month=from_month, to_month=to_month)

    @application.get("/api/analytics/quality")
    def analytics_quality(
        town: str = Query(default=""),
        type: str = Query(default=""),
        bdm: str = Query(default=""),
    ) -> dict[str, Any]:
        conn = db()
        try:
            return analytics_store.quality_tab(conn=conn, town=town, otype=type, bdm=bdm)
        finally:
            conn.close()

    @application.get("/api/analytics/export.csv")
    def analytics_export_csv(
        tab: str = Query(default="overview"),
        town: str = Query(default=""),
        type: str = Query(default=""),
        bdm: str = Query(default=""),
        from_month: str = Query(default=""),
        to_month: str = Query(default=""),
    ) -> Response:
        conn = db()
        try:
            fname, csv_text = analytics_store.export_csv(tab=tab, conn=conn, town=town, otype=type, bdm=bdm, from_month=from_month, to_month=to_month)
            return Response(
                content=csv_text,
                media_type="text/csv; charset=utf-8",
                headers={"Content-Disposition": f'attachment; filename="{fname}"'},
            )
        finally:
            conn.close()

    @application.get("/api/bdms/{bdm_code}/visits/today")
    def today_visits(bdm_code: str) -> dict[str, Any]:
        conn = db()
        try:
            today = datetime.now().strftime("%Y-%m-%d")
            rows = conn.execute(
                """SELECT v.*, o.outlet_name FROM new_visits v
                   JOIN outlets o ON o.outlet_code = v.outlet_code
                   WHERE v.bdm_code=? AND v.visit_date=?
                   ORDER BY v.saved_at DESC""",
                (bdm_code, today),
            ).fetchall()
            return {"date": today, "count": len(rows), "visits": [dict(r) for r in rows]}
        finally:
            conn.close()

    if STATIC_DIR.exists():
        application.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

        @application.get("/")
        def index() -> FileResponse:
            return FileResponse(str(STATIC_DIR / "index.html"))

        @application.get("/live")
        def live_page() -> FileResponse:
            return FileResponse(str(STATIC_DIR / "live.html"))

        @application.get("/analytics")
        def analytics_page() -> FileResponse:
            return FileResponse(str(STATIC_DIR / "analytics.html"))

    return application


app = create_app()
