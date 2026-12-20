"""Tests for v1.2: SSE events, Live Board, Analytics, filters, mini-map, polish."""
from __future__ import annotations

import asyncio
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import CLEAN_DIR
from app.db import seed_db
from app.events import EventBroadcaster, format_sse
from app.config import BUSINESS_TZ
from app.main import create_app


def _make_app(tmp_path: Path, name: str = "v12.db"):
    db_file = tmp_path / name
    seed_db(db_path=db_file, clean_dir=CLEAN_DIR, as_of_date="2026-07-31", force_reseed=True)
    return create_app(db_path=db_file, as_of_date="2026-07-31")


def test_sse_broadcaster_and_format() -> None:
    async def _run() -> dict:
        b = EventBroadcaster()
        sub = b.subscribe()
        assert b.subscriber_count() == 1
        sent = b.publish("visit_saved", {"bdm_code": "BDM002", "outlet_code": "OA0812"})
        assert sent == 1
        msg = await asyncio.wait_for(sub[1].get(), timeout=1.0)
        b.unsubscribe(sub)
        assert b.subscriber_count() == 0
        return msg

    msg = asyncio.run(_run())
    assert msg["event"] == "visit_saved"
    assert msg["data"]["outlet_code"] == "OA0812"
    wire = format_sse("visit_saved", {"outlet_code": "OA0812"})
    assert wire.startswith("event: visit_saved\ndata: ")
    assert wire.endswith("\n\n")
    assert json.loads(wire.split("data: ", 1)[1].strip()) == {"outlet_code": "OA0812"}


def test_save_publishes_sse_event_and_live_board_filters(tmp_path: Path) -> None:
    app = _make_app(tmp_path, "live.db")
    now = datetime.now(BUSINESS_TZ)
    today = now.strftime("%Y-%m-%d")

    captured: list[tuple[str, dict]] = []
    orig_publish = app.state.broadcaster.publish

    def _spy(event_name: str, data: dict) -> int:
        captured.append((event_name, data))
        return orig_publish(event_name, data)

    app.state.broadcaster.publish = _spy

    with TestClient(app) as tc:
        # Empty state on Live Board
        empty = tc.get(f"/api/live-board?date={today}").json()
        assert empty["read_only"] is True
        assert empty["auth_required"] is False
        assert empty["counts"]["total"] == 0
        assert empty["visits"] == []

        # Save 1 verified visit, 1 location_ambiguous with promise, 1 unverifiable revisit
        r1 = tc.post("/api/visits", json={
            "client_visit_id": "v12-ver-1",
            "bdm_code": "BDM006",
            "outlet_code": "OA0662",
            "started_at": (now - timedelta(minutes=4)).isoformat(),
            "saved_at": now.isoformat(),
            "outcome_status": "completed",
            "user_lat": 10.74378,
            "user_lng": 79.137785,
            "gps_accuracy_m": 15.0,
            "collected_amount_rs": 30000,
            "next_order_units": 5,
            "last_promise_status": "Done",
            "checklist": {"blocker": {"choice": "All good", "note": ""}},
        })
        assert r1.status_code == 200

        r2 = tc.post("/api/visits", json={
            "client_visit_id": "v12-amb-1",
            "bdm_code": "BDM002",
            "outlet_code": "OA0812",
            "started_at": (now - timedelta(minutes=3)).isoformat(),
            "saved_at": now.isoformat(),
            "outcome_status": "completed",
            "user_lat": 9.886453,
            "user_lng": 78.094188,
            "gps_accuracy_m": 12.0,
            "confirmed_outlet_ref": "OA0812 — Meenakshi Traders - Branch",
            "collected_amount_rs": 20000,
            "next_order_units": 4,
            "last_promise_status": "Partly",
            "checklist": {"help_committed": {"choice": "Share EMI / scheme poster", "note": "PDF"}},
        })
        assert r2.status_code == 200

        r3 = tc.post("/api/visits", json={
            "client_visit_id": "v12-rev-1",
            "bdm_code": "BDM006",
            "outlet_code": "OA0006",
            "started_at": (now - timedelta(minutes=1)).isoformat(),
            "saved_at": now.isoformat(),
            "outcome_status": "owner_unavailable",
            "checklist": {"quick_note": "Back later"},
        })
        assert r3.status_code == 200

        # SSE events published for all 3 saves
        assert len(captured) == 3
        ev_names = [e for e, _ in captured]
        assert ev_names == ["visit_saved", "visit_saved", "visit_saved"]
        assert captured[1][1]["outlet_code"] == "OA0812"
        assert captured[1][1]["checkin_status"] == "location_ambiguous"
        assert captured[1][1]["promise_status"] == "Partly"
        assert captured[1][1]["saved_at"]

        # Live Board counts & filters
        full = tc.get(f"/api/live-board?date={today}").json()
        assert full["counts"] == {
            "total": 3,
            "verified": 1,
            "location_ambiguous": 1,
            "unverifiable": 1,
            "completed": 2,
            "attempts": 1,
            "collected_rs": 50000,
            "next_order_units": 9,
        }
        only_b2 = tc.get(f"/api/live-board?date={today}&bdm=BDM002").json()
        assert only_b2["counts"]["total"] == 1
        assert only_b2["visits"][0]["outlet_code"] == "OA0812"

        only_amb = tc.get(f"/api/live-board?date={today}&status=location_ambiguous").json()
        assert [v["outlet_code"] for v in only_amb["visits"]] == ["OA0812"]

        only_rev = tc.get(f"/api/live-board?date={today}&status=revisit").json()
        assert [v["outlet_code"] for v in only_rev["visits"]] == ["OA0006"]

        # Different date returns empty
        other = tc.get("/api/live-board?date=2025-01-01").json()
        assert other["counts"]["total"] == 0

        # HTML page served
        page = tc.get("/live")
        assert page.status_code == 200
        assert "Live Board" in page.text


def test_analytics_endpoint_and_page(tmp_path: Path) -> None:
    app = _make_app(tmp_path, "analytics.db")
    now = datetime.now(BUSINESS_TZ)

    with TestClient(app) as tc:
        # Save one visit with promise chip "Done"
        tc.post("/api/visits", json={
            "client_visit_id": "v12-an-1",
            "bdm_code": "BDM006",
            "outlet_code": "OA0662",
            "started_at": (now - timedelta(minutes=2)).isoformat(),
            "saved_at": now.isoformat(),
            "outcome_status": "completed",
            "user_lat": 10.74378,
            "user_lng": 79.137785,
            "gps_accuracy_m": 10.0,
            "last_promise_status": "Done",
            "checklist": {},
        })

        res = tc.get("/api/analytics")
        assert res.status_code == 200
        d = res.json()
        assert len(d["scatter"]) == 820
        assert len(d["bdm_quality"]) == 12
        assert d["correlations"]["all_nonburst"]["pearson_r"] == -0.0227
        assert d["correlations"]["all_nonburst"]["spearman_rho"] == 0.0315
        assert d["correlations"]["all_raw"]["pearson_r"] == -0.0656
        assert d["correlations"]["all_raw"]["spearman_rho"] == -0.019
        assert d["app_visits_summary"]["total_visits"] == 1
        pmap = {x["status"]: x["count"] for x in d["app_visits_summary"]["promise_counts"]}
        cmap = {x["status"]: x["count"] for x in d["app_visits_summary"]["checkin_counts"]}
        assert pmap["Done"] == 1
        assert cmap["verified"] == 1
        assert "old log (not verified)" in d["sources"]["scatter"]
        assert "old log (not verified)" in d["sources"]["bdm_quality"]

        page = tc.get("/analytics")
        assert page.status_code == 200
        assert "Analytics" in page.text


def test_beat_filters_progress_and_rank_breakdown(tmp_path: Path) -> None:
    app = _make_app(tmp_path, "filters.db")
    now = datetime.now(BUSINESS_TZ)
    today = now.strftime("%Y-%m-%d")

    with TestClient(app) as tc:
        # Mark OA0080 (Thanjavur, no coords) as Revisit on BDM006
        tc.post("/api/visits", json={
            "client_visit_id": "v12-f-rev",
            "bdm_code": "BDM006",
            "outlet_code": "OA0080",
            "started_at": (now - timedelta(minutes=1)).isoformat(),
            "saved_at": now.isoformat(),
            "outcome_status": "shop_closed",
            "checklist": {},
        })
        # Mark OA0662 as Done on BDM006
        tc.post("/api/visits", json={
            "client_visit_id": "v12-f-done",
            "bdm_code": "BDM006",
            "outlet_code": "OA0662",
            "started_at": (now - timedelta(minutes=3)).isoformat(),
            "saved_at": now.isoformat(),
            "outcome_status": "completed",
            "checklist": {},
        })

        top = tc.get(f"/api/bdms/BDM006/beat?date={today}").json()
        assert top["beat_progress"]["done_distinct"] == 1
        assert top["beat_progress"]["revisit_distinct"] == 1
        assert top["beat_progress"]["target"] == 7

        slipping = tc.get(f"/api/bdms/BDM006/beat?date={today}&filter=slipping").json()
        assert all(
            o["score_bucket"] in {"sharp_drop", "mild_drop", "missed_last_month", "volatile_or_sliding"}
            for o in slipping["outlets"]
        )

        revisit = tc.get(f"/api/bdms/BDM006/beat?date={today}&filter=revisit").json()
        assert [o["outlet_code"] for o in revisit["outlets"]] == ["OA0080"]

        dups = tc.get(f"/api/bdms/BDM002/beat?date={today}&filter=duplicates").json()
        assert any(o["outlet_code"] == "OA0812" for o in dups["outlets"])
        assert all(o["is_ambiguous_listing"] for o in dups["outlets"])

        brief = tc.get("/api/outlets/OA0812/brief").json()
        sb = brief["score_breakdown"]
        expected = round(100 * sb["value_at_stake"] * sb["lapse_risk"] * sb["neglect_factor"], 1)
        assert abs(expected - sb["priority_score"]) <= 0.2


def test_neighbour_minimap_oa0812_erode_and_nocoord_pair(tmp_path: Path) -> None:
    app = _make_app(tmp_path, "map.db")
    with TestClient(app) as tc:
        # 1. OA0812 / OA0169 (0.0 m exact pin pair)
        b812 = tc.get("/api/outlets/OA0812/brief").json()
        nm812 = b812["neighbour_map"]
        assert nm812["has_coords"] is True
        assert nm812["radius_m"] == 50.0
        codes_812 = {n["outlet_code"]: n for n in nm812["neighbours"]}
        assert "OA0169" in codes_812
        assert codes_812["OA0169"]["distance_m"] == 0.0

        # 2. OA0280 / OA0620 (Erode ~45.3 m pair)
        b280 = tc.get("/api/outlets/OA0280/brief").json()
        nm280 = b280["neighbour_map"]
        assert nm280["has_coords"] is True
        codes_280 = {n["outlet_code"]: n for n in nm280["neighbours"]}
        assert "OA0620" in codes_280
        assert 40.0 <= codes_280["OA0620"]["distance_m"] <= 50.0

        # 3. OA0329 / OA0801 (no coordinates duplicate pair)
        b329 = tc.get("/api/outlets/OA0329/brief").json()
        nm329 = b329["neighbour_map"]
        assert nm329["has_coords"] is False
        codes_329 = {n["outlet_code"]: n for n in nm329["neighbours"]}
        assert "OA0801" in codes_329
        assert codes_329["OA0801"]["distance_m"] is None
        assert codes_329["OA0801"]["relation"] == "paired_duplicate"


def test_polling_fallback_no_cdn_no_continuous_tracking() -> None:
    app_js = Path("app/static/app.js").read_text(encoding="utf-8")
    live_js = Path("app/static/live.js").read_text(encoding="utf-8")
    analytics_js = Path("app/static/analytics.js").read_text(encoding="utf-8")
    htmls = (
        Path("app/static/index.html").read_text(encoding="utf-8")
        + Path("app/static/live.html").read_text(encoding="utf-8")
        + Path("app/static/analytics.html").read_text(encoding="utf-8")
    )
    # SSE + 5s polling fallback wired on both BDM app and Live Board
    assert "EventSource(\"/api/events\")" in live_js
    assert "EventSource(\"/api/events\")" in app_js
    assert "POLL_MS = 5000" in live_js
    assert "5000" in app_js
    assert "Reconnecting — refreshing every 5s" in live_js
    assert "Stream dropped — polling every 5s" in app_js
    assert "No visits saved yet today" in live_js
    # No continuous GPS tracking anywhere!
    assert "watchPosition" not in app_js
    assert "watchPosition" not in live_js
    assert "watchPosition" not in analytics_js
    # No external CDN links
    assert "http://" not in htmls and "https://" not in htmls
    # Honest old-log labels
    assert "old log (not verified)" in app_js
    assert "old log (not verified)" in analytics_js
    # Toast + guarded vibrate + progress ring + skeleton
    assert "navigator.vibrate" in app_js
    assert "showToast" in app_js
    assert "renderProgressRing" in app_js
    assert "skeletonHtml" in app_js
