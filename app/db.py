"""SQLite schema and deterministic seeding from data/clean/*.csv."""
from __future__ import annotations

import csv
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.config import CLEAN_DIR, DB_PATH, DEFAULT_AS_OF_DATE

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS bdms (
    bdm_code TEXT PRIMARY KEY,
    bdm_name TEXT NOT NULL,
    territory TEXT NOT NULL,
    phone_clean TEXT,
    phone_flag TEXT
);

CREATE TABLE IF NOT EXISTS outlets (
    outlet_code TEXT PRIMARY KEY,
    outlet_name TEXT NOT NULL,
    outlet_name_missing INTEGER NOT NULL DEFAULT 0,
    type TEXT NOT NULL,
    town TEXT NOT NULL,
    assigned_bdm_code TEXT NOT NULL,
    owner_name TEXT,
    phone_clean TEXT,
    phone_raw TEXT,
    phone_flag TEXT,
    credit_days_clean INTEGER,
    credit_days_flag TEXT,
    latitude REAL,
    longitude REAL,
    coords_flag TEXT,
    status_clean TEXT,
    status_billing_mismatch INTEGER NOT NULL DEFAULT 0,
    neighbours_within_50m INTEGER NOT NULL DEFAULT 0,
    neighbour_codes_50m TEXT,
    paired_outlet_code TEXT,
    duplicate_pair_rule TEXT,
    pair_display_note TEXT,
    is_hidden_pair_secondary INTEGER NOT NULL DEFAULT 0,
    rank_in_bdm INTEGER,
    priority_score REAL NOT NULL DEFAULT 0.0,
    score_bucket TEXT,
    value_at_stake REAL NOT NULL DEFAULT 0.0,
    lapse_risk REAL NOT NULL DEFAULT 0.0,
    neglect_factor REAL NOT NULL DEFAULT 0.0,
    counter_reason TEXT,
    total_value_6m REAL NOT NULL DEFAULT 0.0,
    total_value_6m_single_code REAL NOT NULL DEFAULT 0.0,
    val_last_month REAL NOT NULL DEFAULT 0.0,
    val_prev_month REAL NOT NULL DEFAULT 0.0,
    mom_pct_change REAL,
    months_billed_6m INTEGER NOT NULL DEFAULT 0,
    last_billing_month TEXT,
    months_since_last_bill INTEGER,
    avg_unit_price REAL,
    days_since_last_visit INTEGER,
    visits_nonburst_90d INTEGER NOT NULL DEFAULT 0,
    last_visit_date TEXT,
    last_visit_purpose TEXT,
    last_visit_remarks TEXT,
    last_visit_ambiguous INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS billing_monthly (
    outlet_code TEXT NOT NULL,
    month TEXT NOT NULL,
    units INTEGER NOT NULL,
    value INTEGER NOT NULL,
    is_zero_billing INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (outlet_code, month)
);

CREATE TABLE IF NOT EXISTS historical_visits (
    visit_id TEXT PRIMARY KEY,
    bdm_code TEXT NOT NULL,
    outlet_code TEXT NOT NULL,
    visit_date_clean TEXT,
    visit_date_ambiguous INTEGER NOT NULL DEFAULT 0,
    check_in_clean TEXT,
    duration_mins_clean INTEGER,
    duration_missing INTEGER NOT NULL DEFAULT 0,
    purpose_clean TEXT,
    remarks_clean TEXT,
    is_closed_or_unavailable INTEGER NOT NULL DEFAULT 0,
    is_off_territory_burst INTEGER NOT NULL DEFAULT 0,
    is_dup_bdm_outlet_date INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS new_visits (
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
    last_promise_text TEXT DEFAULT '',
    last_promise_status TEXT DEFAULT '',
    saved_offline INTEGER NOT NULL DEFAULT 0,
    as_of_date_context TEXT,
    created_at TEXT NOT NULL
);
"""


def ensure_migrations(conn: sqlite3.Connection) -> None:
    """Idempotent schema migrations for existing pre-v1.1 app.db files."""
    cols = {row[1] for row in conn.execute("PRAGMA table_info(new_visits)").fetchall()}
    with conn:
        if "last_promise_text" not in cols:
            conn.execute("ALTER TABLE new_visits ADD COLUMN last_promise_text TEXT DEFAULT ''")
        if "last_promise_status" not in cols:
            conn.execute("ALTER TABLE new_visits ADD COLUMN last_promise_status TEXT DEFAULT ''")


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def _opt_float(val: str) -> float | None:
    s = (val or "").strip()
    return float(s) if s else None


def _opt_int(val: str) -> int | None:
    s = (val or "").strip()
    return int(float(s)) if s else None


def get_conn(db_path: Path = DB_PATH) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def seed_db(
    db_path: Path = DB_PATH,
    clean_dir: Path = CLEAN_DIR,
    as_of_date: str = DEFAULT_AS_OF_DATE,
    force_reseed: bool = False,
) -> dict[str, Any]:
    """Create schema and seed reference tables from data/clean/ without wiping new_visits."""
    conn = get_conn(db_path)
    try:
        conn.executescript(SCHEMA_SQL)
        ensure_migrations(conn)
        existing = conn.execute("SELECT COUNT(*) FROM outlets").fetchone()[0]
        if existing > 0 and not force_reseed:
            return {"seeded": False, "outlets": existing, "as_of_date": as_of_date}

        bdms = _read_csv(clean_dir / "bdms_clean.csv")
        outlets = _read_csv(clean_dir / "outlets_clean.csv")
        features = {r["outlet_code"]: r for r in _read_csv(clean_dir / "outlet_features.csv")}
        ranking = {r["outlet_code"]: r for r in _read_csv(clean_dir / "outlet_priority_ranking.csv")}
        billing = _read_csv(clean_dir / "billing_clean.csv")
        visits = _read_csv(clean_dir / "visits_clean.csv")

        # Lookup whether an outlet's latest non-burst visit had ambiguous DD/MM date
        last_visit_amb_map: dict[str, int] = {}
        for v in visits:
            if v["is_off_territory_burst"] == "0" and v["visit_date_clean"]:
                oc = v["outlet_code"]
                f_lv = features.get(oc, {}).get("last_visit_date", "")
                if f_lv and v["visit_date_clean"] == f_lv and v["visit_date_ambiguous"] == "1":
                    last_visit_amb_map[oc] = 1

        with conn:
            conn.execute("DELETE FROM bdms")
            conn.execute("DELETE FROM outlets")
            conn.execute("DELETE FROM billing_monthly")
            conn.execute("DELETE FROM historical_visits")

            conn.executemany(
                "INSERT INTO bdms (bdm_code, bdm_name, territory, phone_clean, phone_flag) VALUES (?, ?, ?, ?, ?)",
                [
                    (r["bdm_code"], r["bdm_name"], r["territory"], r["phone_clean"], r["phone_flag"])
                    for r in bdms
                ],
            )

            outlet_rows = []
            for o in outlets:
                oc = o["outlet_code"]
                f = features[oc]
                rk = ranking.get(oc)
                is_hidden = 0 if rk is not None else 1
                outlet_rows.append((
                    oc,
                    o["outlet_name_clean"] or f"(Unnamed {oc})",
                    int(o["outlet_name_missing"]),
                    o["type"],
                    o["town_clean"],
                    o["assigned_bdm_code"],
                    o["owner_name_clean"],
                    o["phone_clean"],
                    o["phone_raw"],
                    o["phone_flag"],
                    _opt_int(o["credit_days_clean"]),
                    o["credit_days_flag"],
                    _opt_float(o["latitude"]),
                    _opt_float(o["longitude"]),
                    o["coords_flag"],
                    o["status_clean"],
                    int(f["status_billing_mismatch"]),
                    int(o["neighbours_within_50m"]),
                    o["neighbour_codes_50m"],
                    f["paired_outlet_code"],
                    f["duplicate_pair_rule"],
                    rk["pair_display_note"] if rk else "",
                    is_hidden,
                    int(rk["rank_in_bdm"]) if rk else None,
                    float(f["priority_score"]),
                    f["score_bucket"],
                    float(f["value_at_stake"]),
                    float(f["lapse_risk"]),
                    float(f["neglect_factor"]),
                    f["counter_reason"],
                    # Use combined pair value on primary beat entry (total == Rs 200.04 Cr!)
                    float(rk["total_value_6m"]) if rk else float(f["total_value_6m"]),
                    float(f["total_value_6m"]),
                    float(rk["val_last_month"]) if rk else float(f["val_last_month"]),
                    float(rk["val_prev_month"]) if rk else float(f["val_prev_month"]),
                    _opt_float(f["mom_pct_change"]),
                    int(f["months_billed_6m"]),
                    f["last_billing_month"],
                    _opt_int(f["months_since_last_bill"]),
                    _opt_float(f["avg_unit_price"]),
                    _opt_int(f["days_since_last_visit"]),
                    int(f["visits_nonburst_90d"]),
                    f["last_visit_date"],
                    f["last_visit_purpose"],
                    f["last_visit_remarks"],
                    last_visit_amb_map.get(oc, 0),
                ))

            conn.executemany(
                """INSERT INTO outlets VALUES (
                    ?,?,?,?,?,?,?,?,?,?,
                    ?,?,?,?,?,?,?,?,?,?,
                    ?,?,?,?,?,?,?,?,?,?,
                    ?,?,?,?,?,?,?,?,?,?,
                    ?,?,?,?,?
                )""",
                outlet_rows,
            )

            conn.executemany(
                "INSERT INTO billing_monthly (outlet_code, month, units, value, is_zero_billing) VALUES (?,?,?,?,?)",
                [
                    (r["outlet_code"], r["month"], int(r["units"]), int(r["value"]), int(r["is_zero_billing"]))
                    for r in billing
                ],
            )

            conn.executemany(
                """INSERT INTO historical_visits (
                    visit_id, bdm_code, outlet_code, visit_date_clean, visit_date_ambiguous,
                    check_in_clean, duration_mins_clean, duration_missing, purpose_clean,
                    remarks_clean, is_closed_or_unavailable, is_off_territory_burst, is_dup_bdm_outlet_date
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                [
                    (
                        r["visit_id"], r["bdm_code"], r["outlet_code"],
                        r["visit_date_clean"], int(r["visit_date_ambiguous"]),
                        r["check_in_clean"], _opt_int(r["duration_mins_clean"]),
                        int(r["duration_missing"]), r["purpose_clean"],
                        r["remarks_clean"], int(r["is_closed_or_unavailable"]),
                        int(r["is_off_territory_burst"]), int(r["is_dup_bdm_outlet_date"]),
                    )
                    for r in visits
                ],
            )

            now_iso = datetime.now(timezone.utc).isoformat()
            conn.executemany(
                "INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)",
                [
                    ("as_of_date", as_of_date),
                    ("seeded_at", now_iso),
                    ("data_version", "phase4-v1"),
                ],
            )

        return {
            "seeded": True,
            "bdms": len(bdms),
            "outlets": len(outlets),
            "ranking_entries": len(ranking),
            "billing_rows": len(billing),
            "historical_visits": len(visits),
            "as_of_date": as_of_date,
        }
    finally:
        conn.close()
