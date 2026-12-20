"""Tests for check-in rules, neighbour ambiguity counts, checklists, and FastAPI endpoints."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.checkin import evaluate_checkin, is_outlet_inherently_ambiguous
from app.checklists import MAX_CHECKLIST_ITEMS, get_checklist_for_type
from app.config import CLEAN_DIR, GPS_MAX_ACCURACY_M
from app.db import get_conn, seed_db
from app.config import BUSINESS_TZ
from app.main import create_app


@pytest.fixture()
def client(tmp_path: Path) -> TestClient:
    db_file = tmp_path / "test_app.db"
    seed_db(db_path=db_file, clean_dir=CLEAN_DIR, as_of_date="2026-07-31", force_reseed=True)
    app = create_app(db_path=db_file, as_of_date="2026-07-31")
    with TestClient(app) as tc:
        yield tc


def test_exact_ambiguous_pair_and_outlet_counts(tmp_path: Path) -> None:
    db_file = tmp_path / "ambig.db"
    seed_db(db_path=db_file, clean_dir=CLEAN_DIR, as_of_date="2026-07-31", force_reseed=True)
    conn = get_conn(db_file)
    try:
        rows = [dict(r) for r in conn.execute("SELECT * FROM outlets").fetchall()]
    finally:
        conn.close()
    ambig = [r for r in rows if is_outlet_inherently_ambiguous(r)]
    # 20 exact 0.0m pairs (40) + 1 Erode 45.3m pair (2) + 1 no-coord name+phone pair OA0329/OA0801 (2)
    assert len(ambig) == 44
    ambig_codes = {r["outlet_code"] for r in ambig}
    assert {"OA0812", "OA0169", "OA0329", "OA0801", "OA0280", "OA0620"}.issubset(ambig_codes)


def test_checklists_max_five_items_each() -> None:
    for t in ("General Trade", "Mobile Specialist", "Premium Reseller", "Multi-Yard"):
        items = get_checklist_for_type(t, "OA0001", "30 credit days")
        assert len(items) == MAX_CHECKLIST_ITEMS


def test_checkin_rules_verified_ambiguous_and_unverifiable() -> None:
    clean_outlet = {
        "outlet_code": "OA0662",
        "latitude": 10.743681,
        "longitude": 79.137785,
        "neighbours_within_50m": 0,
        "duplicate_pair_rule": "",
        "paired_outlet_code": "",
    }
    # Verified: ~11m away, accuracy 25m <= 100m
    res_ok = evaluate_checkin(clean_outlet, [], 10.74378, 79.137785, 25.0)
    assert res_ok["checkin_status"] == "verified"

    # Unverifiable: accuracy 101m > 100m limit (Phase 3 Q4)
    assert GPS_MAX_ACCURACY_M == 100.0
    res_acc = evaluate_checkin(clean_outlet, [], 10.74378, 79.137785, 101.0)
    assert res_acc["checkin_status"] == "unverifiable"
    assert "accuracy" in res_acc["checkin_reason"].lower()

    # Unverifiable: >150m away
    res_far = evaluate_checkin(clean_outlet, [], 10.7458, 79.137785, 20.0)
    assert res_far["checkin_status"] == "unverifiable"

    # Unverifiable: GPS denied
    res_denied = evaluate_checkin(clean_outlet, [], None, None, None, gps_error="GPS permission denied.")
    assert res_denied["checkin_status"] == "unverifiable"

    # Unverifiable: no coordinates on outlet
    no_coord = dict(clean_outlet, latitude=None, longitude=None)
    res_nc = evaluate_checkin(no_coord, [], 10.74378, 79.137785, 15.0)
    assert res_nc["checkin_status"] == "unverifiable"

    # Ambiguous: duplicate no-coord pair OA0329 / OA0801
    dup_nc = dict(
        clean_outlet,
        outlet_code="OA0329",
        latitude=None,
        longitude=None,
        duplicate_pair_rule="name_phone_match_no_coords",
        paired_outlet_code="OA0801",
    )
    res_amb = evaluate_checkin(dup_nc, [], 9.92, 78.11, 20.0, confirmed_outlet_ref="OA0329 — Sangeetha Digital")
    assert res_amb["checkin_status"] == "location_ambiguous"
    assert res_amb["confirmation_source"] == "BDM-declared"


def test_api_health_bdms_and_beat_defaults(client: TestClient) -> None:
    h = client.get("/api/health").json()
    assert h["status"] == "ok"
    assert h["as_of_date"] == "2026-07-31"
    assert h["outlets"] == 820
    assert h["ranking_entries"] == 799
    assert h["total_beat_value_6m"] == 2_000_369_000
    assert h["gps_constants"]["max_accuracy_m"] == 100.0

    bdms = client.get("/api/bdms").json()
    assert len(bdms["bdms"]) == 12

    beat7 = client.get("/api/bdms/BDM006/beat").json()
    assert beat7["showing_count"] == 7
    assert beat7["total_in_territory"] == 51

    beat_all = client.get("/api/bdms/BDM006/beat?include_all=true").json()
    assert beat_all["showing_count"] == 51


def test_api_messy_rows_briefs(client: TestClient) -> None:
    # V00002 / OA0662
    b662 = client.get("/api/outlets/OA0662/brief").json()
    assert b662["outlet"]["town"] == "Thanjavur"
    assert "Not recorded" in b662["outlet"]["credit_label"]
    assert len(b662["checklist"]) == 5
    assert b662["last_visit"] is not None

    # Unnamed outlet OA0277
    b277 = client.get("/api/outlets/OA0277/brief").json()
    assert "OA0277" in b277["outlet"]["outlet_name"]

    # Shared-pin pair OA0812 / OA0169
    b812 = client.get("/api/outlets/OA0812/brief").json()
    assert b812["outlet"]["is_ambiguous_listing"] is True
    choice_codes = {c["outlet_code"] for c in b812["confirm_choices"]}
    assert {"OA0812", "OA0169"}.issubset(choice_codes)

    # No-coord name+phone pair OA0329 / OA0801
    b329 = client.get("/api/outlets/OA0329/brief").json()
    assert b329["outlet"]["is_ambiguous_listing"] is True
    assert {c["outlet_code"] for c in b329["confirm_choices"]} == {"OA0329", "OA0801"}


def test_api_visit_save_idempotency_declaration_and_revisit(client: TestClient) -> None:
    from datetime import datetime, timedelta
    now = datetime.now(BUSINESS_TZ)
    t0 = (now - timedelta(minutes=8, seconds=30)).isoformat()
    t1 = now.isoformat()
    t2 = (now - timedelta(minutes=1)).isoformat()

    # 1. Ambiguous outlet without confirmation -> HTTP 400
    r_bad = client.post("/api/visits", json={
        "client_visit_id": "test-ambig-001",
        "bdm_code": "BDM002",
        "outlet_code": "OA0812",
        "started_at": t0,
        "saved_at": t1,
        "outcome_status": "completed",
        "checklist": {"blocker": {"choice": "All good", "note": ""}},
    })
    assert r_bad.status_code == 400

    # 2. Ambiguous outlet WITH 2-button confirmation -> BDM-declared + computed duration 510s
    payload = {
        "client_visit_id": "test-ambig-002",
        "bdm_code": "BDM002",
        "outlet_code": "OA0812",
        "started_at": t0,
        "saved_at": t1,
        "outcome_status": "completed",
        "confirmed_outlet_ref": "OA0812 — Meenakshi Traders - Branch",
        "checklist": {"blocker": {"choice": "All good", "note": ""}},
        "collected_amount_rs": 50000,
        "next_order_units": 5,
    }
    r1 = client.post("/api/visits", json=payload)
    assert r1.status_code == 200
    d1 = r1.json()
    assert d1["duplicate_ignored"] is False
    assert d1["visit"]["duration_seconds"] == 510
    assert d1["visit"]["checkin_status"] == "location_ambiguous"
    assert d1["visit"]["confirmation_source"] == "BDM-declared"

    # 3. Retry same client_visit_id -> idempotent, zero duplicate rows
    r2 = client.post("/api/visits", json=payload)
    assert r2.status_code == 200
    assert r2.json()["duplicate_ignored"] is True

    # 4. Closed / owner_unavailable attempt keeps outlet in beat as "Revisit"
    r3 = client.post("/api/visits", json={
        "client_visit_id": "test-revisit-001",
        "bdm_code": "BDM006",
        "outlet_code": "OA0662",
        "started_at": t2,
        "saved_at": t1,
        "outcome_status": "owner_unavailable",
        "checklist": {"quick_note": "Back at 5 pm"},
    })
    assert r3.status_code == 200
    assert r3.json()["visit"]["duration_seconds"] == 60
    beat_res = client.get("/api/bdms/BDM006/beat?q=OA0662").json()
    assert beat_res["outlets"][0]["today_status"] == "Revisit"

    # 5. Checklist >5 items rejected
    r_too_many = client.post("/api/visits", json={
        "client_visit_id": "test-many-001",
        "bdm_code": "BDM006",
        "outlet_code": "OA0662",
        "started_at": t2,
        "saved_at": t1,
        "checklist": {"a": 1, "b": 2, "c": 3, "d": 4, "e": 5, "f": 6},
    })
    assert r_too_many.status_code == 400

    # 6. Index HTML loads cleanly and contains NO serviceWorker registration
    idx = client.get("/")
    assert idx.status_code == 200
    assert "serviceWorker" not in idx.text


def test_qa_regression_guards() -> None:
    app_js = Path("app/static/app.js").read_text(encoding="utf-8")
    styles = Path("app/static/styles.css").read_text(encoding="utf-8")
    # DEF-01: stale beat search debounce is cancelled and async loadBeat guards state.view
    assert "clearTimeout(state.searchDebounce)" in app_js
    assert 'if (!keepDetail && state.view !== "beat") return;' in app_js
    # DEF-02: concise placeholder fits 360px
    assert 'placeholder="Search name, code, or type"' in app_js
    # DEF-03: opaque surface sticky footer for bright-sun readability
    assert "background: var(--surface);" in styles
    assert "rgba(255, 255, 255, 0.96)" not in styles
    # DEF-04: Refresh GPS forces maximumAge: 0
    assert "maximumAge: forceFresh ? 0 : 15000" in app_js
    # DEF-05: offline save preserves local GPS preview instead of blindly showing unverifiable
    assert "verified (pending sync)" in app_js
    # DEF-06: Saved screen explicitly shows Saved under record + BDM-declared confirmation
    assert "Saved under record:" in app_js
    assert "Confirmed at counter:" in app_js
    # DEF-07: topbar title wrapper shrinks inside flex so long names never overlap as-of badge
    assert ".topbar-left > div" in styles
    assert "flex: 1;" in styles
