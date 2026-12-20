"""Tests for v1.3: Design system, Analytics 2.0, BDM features, and DEMO replay."""
from __future__ import annotations

import asyncio
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import CLEAN_DIR, NEARBY_NEXT_RADIUS_M
from app.db import seed_db
from app.events import DemoReplayController, EventBroadcaster
from app.config import BUSINESS_TZ
from app.main import create_app


def _make_app(tmp_path: Path, name: str = "v13.db"):
    db_file = tmp_path / name
    seed_db(db_path=db_file, clean_dir=CLEAN_DIR, as_of_date="2026-07-31", force_reseed=True)
    return create_app(db_path=db_file, as_of_date="2026-07-31")


def test_design_system_manifest_no_cdn_no_sw() -> None:
    manifest = json.loads(Path("app/static/manifest.json").read_text(encoding="utf-8"))
    assert manifest["start_url"] == "/"
    assert Path("app/static/icon.svg").exists()
    tokens_css = Path("app/static/tokens.css").read_text(encoding="utf-8")
    css = Path("app/static/styles.css").read_text(encoding="utf-8")
    assert '[data-theme="dark"]' in tokens_css
    assert ".bottom-tabs" in css
    assert ".header-tabs" in css
    assert "prefers-reduced-motion: reduce" in css
    htmls = (
        Path("app/static/index.html").read_text(encoding="utf-8")
        + Path("app/static/live.html").read_text(encoding="utf-8")
        + Path("app/static/analytics.html").read_text(encoding="utf-8")
    )
    js_all = (
        Path("app/static/ui.js").read_text(encoding="utf-8")
        + Path("app/static/app.js").read_text(encoding="utf-8")
        + Path("app/static/live.js").read_text(encoding="utf-8")
        + Path("app/static/analytics.js").read_text(encoding="utf-8")
    )
    assert "manifest.json" in htmls
    assert "serviceWorker" not in js_all
    assert "watchPosition" not in js_all
    assert "http://" not in htmls and "https://" not in htmls
    assert "fonts.googleapis" not in css and "fonts.gstatic" not in css


def test_analytics_2_invariants_filters_and_csv(tmp_path: Path) -> None:
    app = _make_app(tmp_path, "an2.db")
    with TestClient(app) as tc:
        # Unfiltered invariants
        ov = tc.get("/api/analytics/overview").json()
        assert ov["kpis"]["total_revenue_rs"] == 2000369000
        assert ov["kpis"]["total_revenue_cr"] == 200.04
        assert ov["kpis"]["active_first_month"] == 457
        assert ov["kpis"]["active_first_month_label"] == "2026-02"
        assert ov["kpis"]["active_latest_month"] == 279
        assert ov["kpis"]["active_latest_month_label"] == "2026-07"
        assert ov["kpis"]["top20_share_pct"] == 70.1
        assert sum(m["total"] for m in ov["stacked_revenue_by_type"]) == 2000369000

        ot = tc.get("/api/analytics/outlets").json()
        assert len(ot["scatter"]) == 820
        assert ot["correlations"]["all_nonburst"]["pearson_r"] == -0.0227
        assert ot["correlations"]["all_nonburst"]["spearman_rho"] == 0.0315
        assert ot["correlations"]["all_raw"]["pearson_r"] == -0.0656
        assert ot["correlations"]["all_raw"]["spearman_rho"] == -0.019
        assert ot["retention"]["cohort_month"] == "2026-02"
        assert ot["retention"]["cohort_size"] == 457

        # Filtered check (Madurai + Mobile Specialist + BDM002 + May-Jul)
        ov_f = tc.get("/api/analytics/overview?town=Madurai&type=Mobile+Specialist&bdm=BDM002&from_month=2026-05&to_month=2026-07").json()
        assert ov_f["kpis"]["total_revenue_rs"] > 0
        assert ov_f["kpis"]["total_revenue_rs"] < 2000369000
        assert len(ov_f["stacked_revenue_by_type"]) == 3

        bd = tc.get("/api/analytics/bdms").json()
        assert len(bd["scorecard"]) == 12
        assert bd["heatmap"]["source_label"] == "old log (not verified)"
        assert len(bd["heatmap"]["grid"]) == 7 and len(bd["heatmap"]["grid"][0]) == 24
        bd_f = tc.get("/api/analytics/bdms?bdm=BDM002").json()
        assert len(bd_f["scorecard"]) == 1
        assert bd_f["heatmap"]["total_rows"] < bd["heatmap"]["total_rows"]

        ql = tc.get("/api/analytics/quality").json()
        assert ql["duration_reliability"]["closed_ge20m_pct"] == 49.8
        assert ql["duration_reliability"]["other_ge20m_pct"] == 49.7
        assert ql["open_duplicates"]["pair_count"] == 22

        # CSV export for all 4 tabs
        for tab in ("overview", "outlets", "bdms", "quality"):
            res = tc.get(f"/api/analytics/export.csv?tab={tab}&bdm=BDM002")
            assert res.status_code == 200
            assert "text/csv" in res.headers["content-type"]
            assert len(res.text.splitlines()) >= 2


def test_bdm_features_followups_talktrack_nearby_recap(tmp_path: Path) -> None:
    app = _make_app(tmp_path, "bdmf.db")
    now = datetime.now(BUSINESS_TZ)
    today = now.strftime("%Y-%m-%d")

    with TestClient(app) as tc:
        # Save Partly promise on OA0812 (BDM002) and Done on OA0215 (BDM002)
        tc.post("/api/visits", json={
            "client_visit_id": "fu-partly-1",
            "bdm_code": "BDM002",
            "outlet_code": "OA0812",
            "started_at": (now - timedelta(minutes=3)).isoformat(),
            "saved_at": now.isoformat(),
            "outcome_status": "completed",
            "confirmed_outlet_ref": "OA0812 — Meenakshi Traders - Branch",
            "last_promise_text": "Share EMI poster",
            "last_promise_status": "Partly",
            "checklist": {},
        })
        tc.post("/api/visits", json={
            "client_visit_id": "fu-done-1",
            "bdm_code": "BDM002",
            "outlet_code": "OA0215",
            "started_at": (now - timedelta(minutes=2)).isoformat(),
            "saved_at": now.isoformat(),
            "outcome_status": "completed",
            "last_promise_text": "Ship display stand",
            "last_promise_status": "Done",
            "checklist": {},
        })

        beat = tc.get(f"/api/bdms/BDM002/beat?date={today}").json()
        fus = beat["follow_ups_due"]
        assert [f["outlet_code"] for f in fus] == ["OA0812"]
        assert fus[0]["status"] == "Partly"

        # Talk-track present on brief & checklist still <= 5
        brief = tc.get("/api/outlets/OA0812/brief").json()
        tt = brief["talk_track"]
        assert tt["say"] and tt["ask"] and tt["offer"]
        assert len(brief["checklist"]) <= 5

        # Nearby next with coords (OA0812) and without coords (OA0329)
        nb_ok = tc.get(f"/api/outlets/OA0812/nearby-next?bdm_code=BDM002&date={today}").json()
        assert nb_ok["has_coords"] is True
        assert nb_ok["radius_m"] == NEARBY_NEXT_RADIUS_M
        assert len(nb_ok["outlets"]) <= 3
        assert all(x["distance_m"] <= NEARBY_NEXT_RADIUS_M for x in nb_ok["outlets"])
        assert all(x["outlet_code"] != "OA0812" for x in nb_ok["outlets"])

        nb_miss = tc.get(f"/api/outlets/OA0329/nearby-next?bdm_code=BDM002&date={today}").json()
        assert nb_miss["has_coords"] is False
        assert nb_miss["outlets"] == []
        assert "No GPS coordinates" in nb_miss["note"]

        # WhatsApp recap & Start-here wired in UI
        js = Path("app/static/app.js").read_text(encoding="utf-8")
        assert "https://wa.me/91" in js
        assert "Open BDM002's beat" in js
        assert "BDM002" in js


def test_demo_replay_in_memory_only_never_writes_db(tmp_path: Path) -> None:
    # Unit-test DemoReplayController emits flagged demo=True events
    async def _run() -> list[dict]:
        b = EventBroadcaster()
        sub = b.subscribe()
        ctrl = DemoReplayController(b, interval_s=0.02)
        await ctrl.start()
        evs = []
        for _ in range(3):
            msg = await asyncio.wait_for(sub[1].get(), timeout=2.0)
            evs.append(msg["data"])
        await ctrl.stop()
        b.unsubscribe(sub)
        return evs

    evs = asyncio.run(_run())
    assert len(evs) == 3
    assert all(e.get("demo") is True for e in evs)

    # API-level check: start + stop DEMO replay leaves DB, Live Board, and Analytics untouched
    app = _make_app(tmp_path, "demo.db")
    with TestClient(app) as tc:
        s = tc.post("/api/live-board/demo/start").json()
        assert s["in_memory_only"] is True
        st = tc.post("/api/live-board/demo/stop").json()
        assert st["running"] is False
        assert tc.get("/api/live-board").json()["counts"]["total"] == 0
        assert tc.get("/api/analytics/quality").json()["app_visits_summary"]["total_visits"] == 0
        assert tc.get("/api/health").json()["new_visits"] == 0
