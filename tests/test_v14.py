"""Tests for v1.4: Sand/Ink/Silver/Mist palette, responsive nav, OA0758 rebound wording, invariants."""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import CLEAN_DIR
from app.db import seed_db
from app.main import create_app

EXPECTED_RANKING_SHA256 = "81d761a4e030a6ede2bd28cbe58b9b3c724bea189ce01f7ebda84501205e0935"
OLD_TERRACOTTA_HEXES = ("#9a3412", "#e2885c", "#f0a07a", "#f6f2eb", "#141210")


def _make_app(tmp_path: Path, name: str = "v14.db"):
    db_file = tmp_path / name
    seed_db(db_path=db_file, clean_dir=CLEAN_DIR, as_of_date="2026-07-31", force_reseed=True)
    return create_app(db_path=db_file, as_of_date="2026-07-31")


def test_sand_ink_palette_and_no_terracotta() -> None:
    static_dir = Path("app/static")
    for p in static_dir.iterdir():
        if p.is_file() and p.suffix in {".css", ".js", ".html", ".svg", ".json"}:
            txt = p.read_text(encoding="utf-8").lower()
            for hx in OLD_TERRACOTTA_HEXES:
                assert hx not in txt, f"Found old hex {hx} in {p.name}"
            assert "terracotta-highlighted" not in txt, f"Stale terracotta copy in {p.name}"
            assert "no sse" not in txt, f"Stale SSE jargon in {p.name}"

    assert (static_dir / "tokens.css").exists()
    for html in ("index.html", "live.html", "analytics.html"):
        body = (static_dir / html).read_text(encoding="utf-8")
        assert "/static/tokens.css" in body
        assert "header-tabs" in body
        assert "bottom-tabs" in body
        assert "side-nav" not in body

    manifest = json.loads((static_dir / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["theme_color"].upper() == "#4D4A42"
    assert manifest["background_color"].upper() == "#F5F5F5"


def test_ranking_hash_unchanged_and_oa0758_rebound(tmp_path: Path) -> None:
    import sqlite3

    db_file = tmp_path / "hash14.db"
    seed_db(db_path=db_file, clean_dir=CLEAN_DIR, as_of_date="2026-07-31", force_reseed=True)

    conn = sqlite3.connect(db_file)
    rows = conn.execute(
        "SELECT outlet_code, priority_score, rank_in_bdm FROM outlets WHERE is_hidden_pair_secondary = 0 ORDER BY outlet_code"
    ).fetchall()
    conn.close()
    assert len(rows) == 799
    digest = hashlib.sha256(json.dumps(rows).encode("utf-8")).hexdigest()
    assert digest == EXPECTED_RANKING_SHA256

    app = create_app(db_path=db_file, as_of_date="2026-07-31")
    with TestClient(app) as tc:
        # Total beat value preserved
        total_val = 0
        for b in tc.get("/api/bdms").json()["bdms"]:
            resp = tc.get(f"/api/bdms/{b['bdm_code']}/beat?include_all=true").json()
            total_val += sum(int(o.get("total_value_6m") or 0) for o in resp["outlets"])
        assert total_val == 2000369000

        # OA0758 display-only rebound wording
        oa = tc.get("/api/outlets/OA0758/brief").json()
        assert oa["outlet"]["outlet_code"] == "OA0758"
        assert oa["talk_track"]["say"].startswith("Rebounded")
        assert "16.1" in oa["talk_track"]["say"]
        assert "1.3" in oa["talk_track"]["say"]
        assert "Steady partner" not in oa["talk_track"]["say"]

        # Analytics invariants unchanged
        ov = tc.get("/api/analytics/overview").json()
        assert ov["kpis"]["total_revenue_rs"] == 2000369000
        assert ov["kpis"]["total_revenue_cr"] == 200.04
        assert ov["kpis"]["active_first_month"] == 457
        assert ov["kpis"]["active_latest_month"] == 279
        assert ov["kpis"]["top20_share_pct"] == 70.1
        ql = tc.get("/api/analytics/quality").json()
        assert ql["duration_reliability"]["closed_ge20m_pct"] == 49.8
        assert ql["duration_reliability"]["other_ge20m_pct"] == 49.7
        assert ql["open_duplicates"]["pair_count"] == 22

    # JS rebound guard present
    app_js = Path("app/static/app.js").read_text(encoding="utf-8")
    assert "isReboundOutlet" in app_js
    assert "formatCounterReason" in app_js
