"""The business day is India time (IST), whatever timezone the server or phone uses.

Regression for the Render deploy: a UTC server stored visit_date in UTC while the
phone asked for its own local date, so the day tally and Live Board stayed empty
between 00:00 and 05:30 IST.
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import BUSINESS_TZ, business_today
from app.main import create_app

# 19:30 UTC on 19 Dec is 01:00 IST on 20 Dec.
STARTED_Z = "2026-12-19T19:28:00.000Z"
SAVED_Z = "2026-12-19T19:30:00.000Z"
IST_DATE = "2026-12-20"


@pytest.fixture
def server_tz(monkeypatch):
    """Switch the process timezone (POSIX only), then restore it."""
    def _set(tz: str) -> None:
        if not hasattr(time, "tzset"):
            pytest.skip("time.tzset is not available on this OS")
        monkeypatch.setenv("TZ", tz)
        time.tzset()

    yield _set
    monkeypatch.undo()
    if hasattr(time, "tzset"):
        time.tzset()


@pytest.mark.parametrize("tz", ["UTC", "America/Los_Angeles", "Asia/Kolkata"])
def test_saved_visit_counts_for_the_ist_day_in_any_server_timezone(tmp_path, server_tz, tz):
    server_tz(tz)
    with TestClient(create_app(db_path=tmp_path / "tz.db")) as client:
        saved = client.post(
            "/api/visits",
            json={
                "client_visit_id": f"tz-{tz.replace('/', '-')}-001",
                "bdm_code": "BDM006",
                "outlet_code": "OA0662",
                "started_at": STARTED_Z,
                "saved_at": SAVED_Z,
                "outcome_status": "owner_unavailable",
            },
        )
        assert saved.status_code == 200
        assert saved.json()["visit"]["visit_date"] == IST_DATE

        beat = client.get("/api/bdms/BDM006/beat", params={"date": IST_DATE}).json()
        assert beat["day_tally"]["attempts"] == 1

        live = client.get("/api/live-board", params={"date": IST_DATE}).json()
        assert len(live["visits"]) == 1


def test_business_today_matches_ist_clock():
    from datetime import datetime

    assert business_today() == datetime.now(BUSINESS_TZ).strftime("%Y-%m-%d")


def test_frontend_uses_ist_date_not_phone_timezone():
    for name in ("app.js", "live.js"):
        js = Path("app/static", name).read_text(encoding="utf-8")
        assert 'timeZone: "Asia/Kolkata"' in js, name
    live_js = Path("app/static/live.js").read_text(encoding="utf-8")
    assert live_js.count('timeZone: "Asia/Kolkata"') >= 2


def test_saved_visit_converts_utc_z_timestamp_to_ist_date(tmp_path):
    """Runs on every OS (including Windows where time.tzset is unavailable)."""
    with TestClient(create_app(db_path=tmp_path / "tz_ist.db")) as client:
        saved = client.post(
            "/api/visits",
            json={
                "client_visit_id": "tz-utc-z-ist-001",
                "bdm_code": "BDM006",
                "outlet_code": "OA0662",
                "started_at": STARTED_Z,
                "saved_at": SAVED_Z,
                "outcome_status": "owner_unavailable",
            },
        )
        assert saved.status_code == 200
        assert saved.json()["visit"]["visit_date"] == IST_DATE
        assert client.get("/api/bdms/BDM006/beat", params={"date": IST_DATE}).json()["day_tally"]["attempts"] == 1
        assert len(client.get("/api/live-board", params={"date": IST_DATE}).json()["visits"]) == 1
