"""Unit and integration tests for scripts/clean_data.py."""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.clean_data import (
    haversine_m,
    normalize_credit_days,
    normalize_phone,
    normalize_purpose,
    normalize_status,
    normalize_town,
    parse_date_dmy,
    run_pipeline,
)


def test_normalize_town_aliases() -> None:
    assert normalize_town("KARUR") == ("Karur", True)
    assert normalize_town("Karur") == ("Karur", False)
    assert normalize_town("Madras") == ("Chennai", True)
    assert normalize_town("CBE") == ("Coimbatore", True)
    assert normalize_town("Cbe") == ("Coimbatore", True)
    assert normalize_town("Tiruppur") == ("Tirupur", True)
    assert normalize_town("Tiruchirappalli") == ("Trichy", True)
    assert normalize_town("Mdu") == ("Madurai", True)
    assert normalize_town("Tanjore") == ("Thanjavur", True)
    assert normalize_town("Nellai") == ("Tirunelveli", True)


def test_normalize_status() -> None:
    assert normalize_status("ACTIVE") == ("Active", "normalized_case")
    assert normalize_status("active") == ("Active", "normalized_case")
    assert normalize_status("Dormant") == ("Dormant", "clean")
    assert normalize_status("") == ("", "missing")
    assert normalize_status("Hold") == ("Hold", "clean")


def test_normalize_credit_days() -> None:
    assert normalize_credit_days("COD") == ("0", "cod_mapped_to_0")
    assert normalize_credit_days("30 days") == ("30", "stripped_text")
    assert normalize_credit_days("30") == ("30", "clean")
    assert normalize_credit_days("0") == ("0", "clean")
    assert normalize_credit_days("") == ("", "missing")


def test_normalize_phone() -> None:
    assert normalize_phone("9876543210") == ("9876543210", "clean")
    assert normalize_phone("+91 88889 93434") == ("8888993434", "stripped_country_code")
    assert normalize_phone("916495562933") == ("6495562933", "stripped_country_code")
    assert normalize_phone("62215-26210") == ("6221526210", "stripped_punctuation")
    assert normalize_phone("0") == ("", "placeholder_zero")
    assert normalize_phone("") == ("", "missing")


def test_normalize_purpose() -> None:
    assert normalize_purpose("followup") == ("Follow-up", "normalized")
    assert normalize_purpose("Follow up") == ("Follow-up", "normalized")
    assert normalize_purpose("routine") == ("Routine Visit", "normalized")
    assert normalize_purpose("Routine visit") == ("Routine Visit", "normalized")
    assert normalize_purpose("Collection") == ("Collection", "clean")
    assert normalize_purpose("") == ("", "missing")


def test_parse_date_dmy_and_ambiguity() -> None:
    assert parse_date_dmy("2026-07-04") == ("2026-07-04", "iso", False)
    assert parse_date_dmy("22/12/2024") == ("2024-12-22", "dmy_slash", False)
    assert parse_date_dmy("05/07/2026") == ("2026-07-05", "dmy_slash", True)
    assert parse_date_dmy("05/05/2026") == ("2026-05-05", "dmy_slash", False)
    assert parse_date_dmy("22-Jul-21") == ("2021-07-22", "d_mon_yy", False)


def test_haversine_zero_and_known_distance() -> None:
    assert haversine_m(9.922172, 78.075348, 9.922172, 78.075348) == 0.0
    # ~111m per 0.001 degree latitude
    d = haversine_m(10.0, 78.0, 10.001, 78.0)
    assert 105.0 <= d <= 115.0


def test_pipeline_preserves_all_rows_and_idempotent(tmp_path: Path) -> None:
    out1 = tmp_path / "run1"
    out2 = tmp_path / "run2"
    s1 = run_pipeline(Path("data/raw"), out1)
    s2 = run_pipeline(Path("data/raw"), out2)
    assert s1 == s2
    assert s1["row_counts"]["bdms_raw"] == s1["row_counts"]["bdms_clean"] == 12
    assert s1["row_counts"]["outlets_raw"] == s1["row_counts"]["outlets_clean"] == 820
    assert s1["row_counts"]["billing_raw"] == s1["row_counts"]["billing_clean"] == 2142
    assert s1["row_counts"]["visits_raw"] == s1["row_counts"]["visits_clean"] == 5904
    # All visits fall strictly in May-Jul 2026 under evidence-backed DMY parsing
    assert list(s1["visits"]["visit_months"].keys()) == ["2026-05", "2026-06", "2026-07"]
    # Canonical 12 towns
    assert s1["outlets"]["town_clean_unique"] == 12
    # Check deterministic byte-identical outputs
    for name in [
        "bdms_clean.csv",
        "outlets_clean.csv",
        "billing_clean.csv",
        "visits_clean.csv",
        "outlet_bdm_mapping_compare.csv",
        "shared_wall_pairs.csv",
    ]:
        assert (out1 / name).read_text(encoding="utf-8") == (out2 / name).read_text(encoding="utf-8")
    # Spot check V00002 is preserved with raw values and flags
    with (out1 / "visits_clean.csv").open(encoding="utf-8") as f:
        vrows = {r["visit_id"]: r for r in csv.DictReader(f)}
    v2 = vrows["V00002"]
    assert v2["outlet_code"] == "OA0662"
    assert v2["duration_missing"] == "1"
    assert v2["purpose_raw"] == "followup"
    assert v2["purpose_clean"] == "Follow-up"
    assert v2["is_closed_or_unavailable"] == "1"
