"""Unit and integration tests for Phase 2 feature table & baseline scoring."""
from __future__ import annotations

import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.build_features_and_score import (
    build_all,
    compute_priority_score,
    make_counter_reason,
)


def test_burst_exclusion_and_row_counts(tmp_path: Path) -> None:
    # Run against copied clean dir by checking default outputs exist and match counts
    with Path("data/clean/outlet_features.csv").open(encoding="utf-8") as f:
        feats = list(csv.DictReader(f))
    with Path("data/clean/outlet_priority_ranking.csv").open(encoding="utf-8") as f:
        rank = list(csv.DictReader(f))
    assert len(feats) == 820
    # 20 exact 0.0m same-owner pairs + 1 no-coord name+phone pair (OA0329/OA0801)
    # folded in ranking display WITHOUT deleting master records
    assert len(rank) == 799
    total_burst_excl = sum(int(r["burst_visits_excluded"]) for r in feats)
    assert total_burst_excl == 260
    # Every ranked outlet has a non-empty counter reason
    assert all(r["counter_reason"].strip() for r in rank)
    # 21 primary rows carry pair_display_note (showing the billing-history code)
    assert sum(1 for r in rank if r["pair_display_note"].strip()) == 21
    codes = {r["outlet_code"] for r in rank}
    assert "OA0329" in codes and "OA0801" not in codes
    assert "OA0812" in codes and "OA0169" not in codes


def test_total_beat_value_matches_billing_total_and_four_both_billed_pairs() -> None:
    with Path("data/clean/billing_clean.csv").open(encoding="utf-8") as f:
        billing_total = sum(int(r["value"]) for r in csv.DictReader(f))
    with Path("data/clean/outlet_priority_ranking.csv").open(encoding="utf-8") as f:
        rank = list(csv.DictReader(f))
    beat_total = sum(int(round(float(r["total_value_6m"]))) for r in rank)
    assert billing_total == 2_000_369_000
    assert beat_total == billing_total

    # Confirm the exact 4 both-billed folded pairs have combined values in the primary row
    rmap = {r["outlet_code"]: r for r in rank}
    assert int(float(rmap["OA0806"]["total_value_6m"])) == 650_000     # 582k + 68k
    assert int(float(rmap["OA0815"]["total_value_6m"])) == 8_004_000   # 7541k + 463k
    assert int(float(rmap["OA0471"]["total_value_6m"])) == 13_976_000  # 13761k + 215k
    assert int(float(rmap["OA0816"]["total_value_6m"])) == 14_203_000  # 10146k + 4057k


def test_priority_score_ordering_prefers_high_value_slipping() -> None:
    big_slip, _, _, b1 = compute_priority_score(
        total_value_6m=1.5e7, value_at_stake=0.85, months_billed_6m=6,
        months_since_last_bill=0, mom_pct_change=-0.55, trend_3m_slope=-1e6,
        val_cv=0.4, days_since_last_visit=25, visits_nonburst_90d=5,
    )
    tiny_dead, _, _, b2 = compute_priority_score(
        total_value_6m=68000, value_at_stake=0.01, months_billed_6m=1,
        months_since_last_bill=5, mom_pct_change=None, trend_3m_slope=0.0,
        val_cv=None, days_since_last_visit=45, visits_nonburst_90d=2,
    )
    ghost, _, _, b3 = compute_priority_score(
        total_value_6m=0, value_at_stake=0.0, months_billed_6m=0,
        months_since_last_bill=None, mom_pct_change=None, trend_3m_slope=0.0,
        val_cv=None, days_since_last_visit=60, visits_nonburst_90d=1,
    )
    assert b1 == "sharp_drop"
    assert b2 == "lapsed_2m_plus"
    assert b3 == "never_billed"
    assert big_slip > tiny_dead > ghost


def test_mild_drop_reason_matches_bucket() -> None:
    feat = {
        "total_value_6m": 9109000,
        "val_last_month": 1820000,
        "val_prev_month": 2250000,
        "months_billed_6m": 6,
        "months_since_last_bill": 0,
        "mom_pct_change": -0.191,
        "trend_3m_slope": -100000,
        "days_since_last_visit": 9,
        "visits_nonburst_90d": 7,
        "last_billing_month": "2026-07",
        "paired_outlet_code": "",
        "avg_monthly_val_active": 1518000,
    }
    reason = make_counter_reason(feat, "2026-07")
    assert "dropped 19%" in reason.lower()
