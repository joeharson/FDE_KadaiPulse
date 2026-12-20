"""Tests for v1.1 features: responsive shell, promise carried forward, day tally, UX polish."""
from __future__ import annotations

import sqlite3
import sys
from datetime import datetime, timedelta
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import CLEAN_DIR
from app.db import seed_db
from app.config import BUSINESS_TZ
from app.main import create_app


def test_responsive_two_pane_shell_present() -> None:
    html = Path("app/static/index.html").read_text(encoding="utf-8")
    css = Path("app/static/styles.css").read_text(encoding="utf-8")
    js = Path("app/static/app.js").read_text(encoding="utf-8")
    assert 'id="pane-list"' in html and 'id="pane-detail"' in html
    assert "@media (min-width: 600px)" in css
    assert "@media (min-width: 1024px)" in css
    assert "max-width: 1200px" in css
    assert "grid-template-columns:" in css
    assert "isWide()" in js


def test_migration_idempotent_on_old_db(tmp_path: Path) -> None:
    db_file = tmp_path / "old_v10.db"
    conn = sqlite3.connect(str(db_file))
    # Simulate a pre-v1.1 new_visits table WITHOUT last_promise_text / last_promise_status
    conn.execute(
        """CREATE TABLE new_visits (
            client_visit_id TEXT PRIMARY KEY,
            bdm_code TEXT NOT NULL,
            outlet_code TEXT NOT NULL,
            outlet_type TEXT NOT NULL,
            visit_date TEXT NOT NULL,
            started_at TEXT NOT NULL,
            saved_at TEXT NOT NULL,
            duration_seconds INTEGER NOT NULL,
            outcome_status TEXT NOT NULL,
            checkin_status TEXT NOT NULL,
            checkin_reason TEXT,
            distance_m REAL,
            gps_accuracy_m REAL,
            user_lat REAL,
            user_lng REAL,
            confirmed_outlet_ref TEXT,
            confirmation_source TEXT,
            checklist_json TEXT NOT NULL,
            collected_amount_rs INTEGER,
            next_order_units INTEGER,
            next_order_tier TEXT,
            saved_offline INTEGER NOT NULL DEFAULT 0,
            as_of_date_context TEXT,
            created_at TEXT NOT NULL
        )"""
    )
    conn.execute(
        """INSERT INTO new_visits VALUES (
            'legacy-001','BDM002','OA0812','Mobile Specialist','2026-12-19',
            '2026-12-19T10:00:00+05:30','2026-12-19T10:05:00+05:30',300,'completed',
            'location_ambiguous','Shares pin',0.0,15.0,9.886453,78.094188,
            'OA0812 — Meenakshi Traders - Branch','BDM-declared',
            '{"help_committed":{"choice":"Flag mid-tier allocation","note":"Call Mon"}}',
            10000,4,'Mid (79-94k)',0,'2026-07-31','2026-12-19T10:05:00+05:30'
        )"""
    )
    conn.commit()
    conn.close()

    # Run seed_db twice — migration must add columns AND preserve existing row
    seed_db(db_path=db_file, clean_dir=CLEAN_DIR, as_of_date="2026-07-31")
    seed_db(db_path=db_file, clean_dir=CLEAN_DIR, as_of_date="2026-07-31")

    conn = sqlite3.connect(str(db_file))
    cols = {r[1] for r in conn.execute("PRAGMA table_info(new_visits)").fetchall()}
    rows = conn.execute("SELECT client_visit_id, last_promise_text, last_promise_status FROM new_visits").fetchall()
    conn.close()
    assert "last_promise_text" in cols
    assert "last_promise_status" in cols
    assert len(rows) == 1
    assert rows[0][0] == "legacy-001"


def test_promise_carried_forward_lifecycle(tmp_path: Path) -> None:
    db_file = tmp_path / "promise.db"
    seed_db(db_path=db_file, clean_dir=CLEAN_DIR, as_of_date="2026-07-31", force_reseed=True)
    app = create_app(db_path=db_file, as_of_date="2026-07-31")
    now = datetime.now(BUSINESS_TZ)
    t0 = (now - timedelta(minutes=5)).isoformat()
    t1 = now.isoformat()

    with TestClient(app) as tc:
        # 1. First visit: NO app-saved promise (never invented from old log!)
        b1 = tc.get("/api/outlets/OA0812/brief").json()
        assert b1["last_promise"] is None
        assert len(b1["checklist"]) == 5

        # 2. Save first visit with concrete help_committed
        r1 = tc.post("/api/visits", json={
            "client_visit_id": "prom-v1",
            "bdm_code": "BDM002",
            "outlet_code": "OA0812",
            "started_at": t0,
            "saved_at": t1,
            "outcome_status": "completed",
            "confirmed_outlet_ref": "OA0812 — Meenakshi Traders - Branch",
            "checklist": {
                "blocker": {"choice": "All good", "note": ""},
                "help_committed": {"choice": "Share EMI / scheme poster", "note": "WhatsApp PDF"},
            },
            "collected_amount_rs": 25000,
            "next_order_units": 6,
        })
        assert r1.status_code == 200

        # 3. Reopen brief: last promise MUST appear with exact text & saved date
        b2 = tc.get("/api/outlets/OA0812/brief").json()
        assert b2["last_promise"] is not None
        assert b2["last_promise"]["text"] == "Share EMI / scheme poster — WhatsApp PDF"
        assert b2["last_promise"]["saved_date"] == now.strftime("%Y-%m-%d")
        assert len(b2["checklist"]) == 5  # still strictly 5 items!

        # 4. Save second visit with follow-up chip "Partly"
        r2 = tc.post("/api/visits", json={
            "client_visit_id": "prom-v2",
            "bdm_code": "BDM002",
            "outlet_code": "OA0812",
            "started_at": (now + timedelta(minutes=1)).isoformat(),
            "saved_at": (now + timedelta(minutes=3)).isoformat(),
            "outcome_status": "completed",
            "confirmed_outlet_ref": "OA0812 — Meenakshi Traders - Branch",
            "last_promise_text": b2["last_promise"]["text"],
            "last_promise_status": "Partly",
            "checklist": {
                "help_committed": {"choice": "None needed", "note": ""},
            },
        })
        assert r2.status_code == 200
        saved2 = r2.json()["visit"]
        assert saved2["last_promise_status"] == "Partly"
        assert saved2["last_promise_text"] == "Share EMI / scheme poster — WhatsApp PDF"

        # 5. Next reopen: "None needed" should NOT overwrite the real promise
        b3 = tc.get("/api/outlets/OA0812/brief").json()
        assert b3["last_promise"]["text"] == "Share EMI / scheme poster — WhatsApp PDF"


def test_day_tally_api_and_ui_label(tmp_path: Path) -> None:
    db_file = tmp_path / "tally.db"
    seed_db(db_path=db_file, clean_dir=CLEAN_DIR, as_of_date="2026-07-31", force_reseed=True)
    app = create_app(db_path=db_file, as_of_date="2026-07-31")
    now = datetime.now(BUSINESS_TZ)
    today_str = now.strftime("%Y-%m-%d")
    yesterday_str = (now - timedelta(days=1)).strftime("%Y-%m-%d")

    with TestClient(app) as tc:
        # 1 completed visit + 1 owner_unavailable attempt by BDM006
        r1 = tc.post("/api/visits", json={
            "client_visit_id": "tally-done-1",
            "bdm_code": "BDM006",
            "outlet_code": "OA0080",
            "started_at": (now - timedelta(minutes=6)).isoformat(),
            "saved_at": now.isoformat(),
            "outcome_status": "completed",
            "collected_amount_rs": 40000,
            "next_order_units": 5,
            "checklist": {"blocker": {"choice": "All good", "note": ""}},
        })
        assert r1.status_code == 200
        r2 = tc.post("/api/visits", json={
            "client_visit_id": "tally-att-1",
            "bdm_code": "BDM006",
            "outlet_code": "OA0662",
            "started_at": (now - timedelta(minutes=2)).isoformat(),
            "saved_at": now.isoformat(),
            "outcome_status": "owner_unavailable",
            "checklist": {"quick_note": "Back at 5"},
        })
        assert r2.status_code == 200

        beat_today = tc.get(f"/api/bdms/BDM006/beat?date={today_str}").json()
        assert beat_today["day_tally"] == {
            "date": today_str,
            "done": 1,
            "attempts": 1,
            "collected_rs": 40000,
            "next_order_units": 5,
        }

        # Different device date returns zeros (strictly scoped to device date!)
        beat_yest = tc.get(f"/api/bdms/BDM006/beat?date={yesterday_str}").json()
        assert beat_yest["day_tally"] == {
            "date": yesterday_str,
            "done": 0,
            "attempts": 0,
            "collected_rs": 0,
            "next_order_units": 0,
        }

    js = Path("app/static/app.js").read_text(encoding="utf-8")
    assert "India date:" in js
    assert "day-tally" in js


def test_ux_polish_a11y_and_states() -> None:
    html = Path("app/static/index.html").read_text(encoding="utf-8")
    css = Path("app/static/styles.css").read_text(encoding="utf-8")
    js = Path("app/static/app.js").read_text(encoding="utf-8")
    assert "focus-visible" in css
    assert "prefers-reduced-motion: reduce" in css
    assert 'aria-label="Go back"' in html
    assert 'aria-label="Search outlets' in js
    assert 'id="draft-status"' in js
    assert "btn-retry-beat" in js
    assert "btn-retry-brief" in js
    assert "btn-retry-bdms" in js
    assert "Offline queue:" in js
    # Tap targets >= 48px defined in CSS
    assert "min-height: 48px;" in css
    assert "min-width: 48px;" in css
    # Saved screen must not render a duplicate Back button when nextStop is null
    assert 'nextStop ? `<div class="mt-12"><button id="btn-back-beat-2"' in js
    # Only renderVisit should wire [data-promise-status] (no dangling copies in renderBrief/renderSaved)
    assert js.count('querySelectorAll("[data-promise-status]")') == 1



