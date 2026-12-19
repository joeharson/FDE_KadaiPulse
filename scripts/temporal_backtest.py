"""Leak-free temporal backtest comparing the transparent baseline score against
a regularised Logistic Regression and a small Decision Tree (max_depth=3).

Split:
- Features window: billing 2026-02..2026-05 + non-burst visits 2026-05-01..2026-05-31
- Target window:   billing 2026-06..2026-07 (never touched in features)
- Out-of-sample CV for ML models: Leave-One-BDM-Territory-Out (12 folds, no random split)
- Metric: mean precision@k per BDM (k=5, k=10), plus ROC-AUC.
"""
from __future__ import annotations

import csv
import json
import math
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from statistics import mean, pstdev

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.tree import DecisionTreeClassifier

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.build_features_and_score import compute_priority_score, lin_slope, month_diff, percentile_ranks

CLEAN = Path("data/clean")
FEAT_MONTHS = ["2026-02", "2026-03", "2026-04", "2026-05"]
TGT_MONTHS = ["2026-06", "2026-07"]
AS_OF_DT = datetime.strptime("2026-05-31", "%Y-%m-%d").date()


def read_csv(name: str) -> list[dict[str, str]]:
    with (CLEAN / name).open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def precision_at_k_by_bdm(rows: list[dict], score_key: str, target_key: str, k: int) -> float:
    by_b: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        by_b[r["bdm_code"]].append(r)
    ps = []
    for b, grp in by_b.items():
        if len(grp) < 1:
            continue
        grp_s = sorted(grp, key=lambda x: (-float(x[score_key]), x["outlet_code"]))
        top_k = grp_s[: min(k, len(grp_s))]
        ps.append(sum(int(x[target_key]) for x in top_k) / len(top_k))
    return float(mean(ps)) if ps else 0.0


def main() -> None:
    outlets = read_csv("outlets_clean.csv")
    billing = read_csv("billing_clean.csv")
    visits = read_csv("visits_clean.csv")

    bm: dict[str, dict[str, tuple[int, float]]] = defaultdict(dict)
    for r in billing:
        bm[r["outlet_code"]][r["month"]] = (int(r["units"]), float(r["value"]))

    v_may_nb: dict[str, list[dict[str, str]]] = defaultdict(list)
    for v in visits:
        vd = v["visit_date_clean"]
        if vd and "2026-05-01" <= vd <= "2026-05-31" and v["is_off_territory_burst"] == "0":
            v_may_nb[v["outlet_code"]].append(v)

    # Universe: outlets that billed (>0 units) at least once in Feb-May
    dataset: list[dict] = []
    for o in outlets:
        oc = o["outlet_code"]
        fmap = bm[oc]
        pos_f = [m for m in FEAT_MONTHS if fmap.get(m, (0, 0.0))[0] > 0]
        if not pos_f:
            continue
        vals_f = [fmap.get(m, (0, 0.0))[1] for m in FEAT_MONTHS]
        pos_vals_f = [fmap[m][1] for m in pos_f]
        tot_f = sum(vals_f)
        avg_active_f = mean(pos_vals_f)
        val_may = fmap.get("2026-05", (0, 0.0))[1]
        val_apr = fmap.get("2026-04", (0, 0.0))[1]
        mom = ((val_may - val_apr) / val_apr) if val_apr > 0 else None
        slope3 = lin_slope([fmap.get(m, (0, 0.0))[1] for m in ["2026-03", "2026-04", "2026-05"]])
        cv = (pstdev(pos_vals_f) / avg_active_f) if len(pos_vals_f) >= 2 and avg_active_f > 0 else 0.0
        last_bm = max(pos_f)
        mslb = month_diff("2026-05", last_bm)

        vn = sorted(v_may_nb[oc], key=lambda x: x["visit_date_clean"])
        dslv = (AS_OF_DT - datetime.strptime(vn[-1]["visit_date_clean"], "%Y-%m-%d").date()).days if vn else 45
        closed_rate = (sum(int(x["is_closed_or_unavailable"]) for x in vn) / len(vn)) if vn else 0.0

        # Targets in Jun-Jul (STRICTLY FUTURE)
        jun_val = fmap.get("2026-06", (0, 0.0))[1]
        jul_val = fmap.get("2026-07", (0, 0.0))[1]
        jun_u = fmap.get("2026-06", (0, 0.0))[0]
        jul_u = fmap.get("2026-07", (0, 0.0))[0]
        stopped_both = int(jun_u == 0 and jul_u == 0)
        avg_fut = (jun_val + jul_val) / 2.0
        lapsed_or_halved = int(stopped_both == 1 or avg_fut <= 0.5 * avg_active_f)
        rev_drop_val = max(0.0, avg_active_f - avg_fut)

        dataset.append({
            "outlet_code": oc,
            "bdm_code": o["assigned_bdm_code"],
            "town": o["town_clean"],
            "total_val_f": tot_f,
            "avg_active_f": avg_active_f,
            "months_billed_f": len(pos_f),
            "mslb": mslb,
            "val_may": val_may,
            "mom": mom if mom is not None else -1.0 if val_apr > 0 else 0.0,
            "mom_raw": mom,
            "slope3_norm": slope3 / max(1.0, avg_active_f),
            "cv": cv,
            "visits_may": len(vn),
            "dslv": dslv,
            "closed_rate": closed_rate,
            "y_stop": stopped_both,
            "y_drop50": lapsed_or_halved,
            "rev_drop_val": rev_drop_val,
        })

    # Compute baseline priority score strictly from Feb-May features
    pos_pcts = percentile_ranks([r["total_val_f"] for r in dataset])
    by_t: dict[str, list[int]] = defaultdict(list)
    for i, r in enumerate(dataset):
        by_t[r["town"]].append(i)
    terr_p90: dict[str, float] = {}
    for t, idxs in by_t.items():
        vals = sorted(dataset[i]["total_val_f"] for i in idxs)
        terr_p90[t] = vals[min(len(vals) - 1, int(math.floor(0.9 * (len(vals) - 1))))]

    for i, r in enumerate(dataset):
        vas = 0.7 * min(1.0, r["total_val_f"] / max(1.0, terr_p90[r["town"]])) + 0.3 * pos_pcts[i]
        sc, _, _, _ = compute_priority_score(
            total_value_6m=r["total_val_f"],
            value_at_stake=vas,
            months_billed_6m=r["months_billed_f"],
            months_since_last_bill=r["mslb"],
            mom_pct_change=r["mom_raw"],
            trend_3m_slope=r["slope3_norm"],
            val_cv=r["cv"],
            days_since_last_visit=r["dslv"] if r["visits_may"] > 0 else None,
            visits_nonburst_90d=r["visits_may"],
        )
        r["baseline_score"] = sc
        # Also test lapse-only rule (no value weighting) just to see the precision vs value trade-off
        r["lapse_only_score"] = float(r["mslb"]) * 10.0 - float(r["months_billed_f"])

    feat_cols = ["months_billed_f", "mslb", "mom", "slope3_norm", "cv", "visits_may", "dslv", "closed_rate", "total_val_f"]
    X = np.array([[r[c] for c in feat_cols] for r in dataset], dtype=float)
    groups = np.array([r["bdm_code"] for r in dataset])
    unique_bdms = sorted(set(groups))

    results: dict[str, dict] = {}
    for target_col, target_label in [
        ("y_drop50", "Stopped in Jun-Jul OR dropped >=50% vs Feb-May avg"),
        ("y_stop", "Stopped billing completely (0 units in both Jun & Jul)"),
    ]:
        y = np.array([r[target_col] for r in dataset], dtype=int)
        p_lr = np.zeros(len(dataset), dtype=float)
        p_dt = np.zeros(len(dataset), dtype=float)
        for b in unique_bdms:
            tr = groups != b
            te = groups == b
            lr = Pipeline([
                ("scaler", StandardScaler()),
                ("clf", LogisticRegression(C=0.5, max_iter=1000, class_weight="balanced", random_state=42)),
            ])
            lr.fit(X[tr], y[tr])
            p_lr[te] = lr.predict_proba(X[te])[:, 1]

            dt = DecisionTreeClassifier(max_depth=3, min_samples_leaf=15, class_weight="balanced", random_state=42)
            dt.fit(X[tr], y[tr])
            p_dt[te] = dt.predict_proba(X[te])[:, 1]

        for i, r in enumerate(dataset):
            r["lr_score"] = float(p_lr[i])
            r["lr_x_val"] = float(p_lr[i]) * float(r["total_val_f"])
            r["dt_score"] = float(p_dt[i])

        # Also check value-at-risk captured in top 5 per BDM
        def top_k_rev_share(key: str, k: int) -> float:
            by_b: dict[str, list[dict]] = defaultdict(list)
            for r in dataset:
                by_b[r["bdm_code"]].append(r)
            picked = sum(
                sum(x["rev_drop_val"] for x in sorted(g, key=lambda z: (-float(z[key]), z["outlet_code"]))[:k])
                for g in by_b.values()
            )
            total = sum(r["rev_drop_val"] for r in dataset)
            return picked / total * 100.0 if total else 0.0

        # Random expected precision = base rate
        base_rate = float(y.mean())
        results[target_col] = {
            "label": target_label,
            "sample_size": len(dataset),
            "positives": int(y.sum()),
            "base_rate_pct": round(base_rate * 100, 1),
            "baseline": {
                "p@5": round(precision_at_k_by_bdm(dataset, "baseline_score", target_col, 5), 3),
                "p@10": round(precision_at_k_by_bdm(dataset, "baseline_score", target_col, 10), 3),
                "auc": round(float(roc_auc_score(y, [r["baseline_score"] for r in dataset])), 3),
                "lost_rev_captured_top5_pct": round(top_k_rev_share("baseline_score", 5), 1),
            },
            "lapse_only_rule": {
                "p@5": round(precision_at_k_by_bdm(dataset, "lapse_only_score", target_col, 5), 3),
                "p@10": round(precision_at_k_by_bdm(dataset, "lapse_only_score", target_col, 10), 3),
                "auc": round(float(roc_auc_score(y, [r["lapse_only_score"] for r in dataset])), 3),
                "lost_rev_captured_top5_pct": round(top_k_rev_share("lapse_only_score", 5), 1),
            },
            "logistic_regression": {
                "p@5": round(precision_at_k_by_bdm(dataset, "lr_score", target_col, 5), 3),
                "p@10": round(precision_at_k_by_bdm(dataset, "lr_score", target_col, 10), 3),
                "auc": round(float(roc_auc_score(y, p_lr)), 3),
                "lost_rev_captured_top5_pct": round(top_k_rev_share("lr_score", 5), 1),
            },
            "logistic_prob_x_value": {
                "p@5": round(precision_at_k_by_bdm(dataset, "lr_x_val", target_col, 5), 3),
                "p@10": round(precision_at_k_by_bdm(dataset, "lr_x_val", target_col, 10), 3),
                "auc": round(float(roc_auc_score(y, [r["lr_x_val"] for r in dataset])), 3),
                "lost_rev_captured_top5_pct": round(top_k_rev_share("lr_x_val", 5), 1),
            },
            "decision_tree_depth3": {
                "p@5": round(precision_at_k_by_bdm(dataset, "dt_score", target_col, 5), 3),
                "p@10": round(precision_at_k_by_bdm(dataset, "dt_score", target_col, 10), 3),
                "auc": round(float(roc_auc_score(y, p_dt)), 3),
                "lost_rev_captured_top5_pct": round(top_k_rev_share("dt_score", 5), 1),
            },
        }

    # Additional slice (HEADLINE): May-active outlets only (removes already-lapsed Feb-Apr shops)
    may_active = [r for r in dataset if r["val_may"] > 0]
    X_ma = np.array([[r[c] for c in feat_cols] for r in may_active], dtype=float)
    y_ma = np.array([r["y_drop50"] for r in may_active], dtype=int)
    g_ma = np.array([r["bdm_code"] for r in may_active])
    p_lr_ma = np.zeros(len(may_active), dtype=float)
    for b in sorted(set(g_ma)):
        tr, te = g_ma != b, g_ma == b
        lr = Pipeline([
            ("scaler", StandardScaler()),
            ("clf", LogisticRegression(C=0.5, max_iter=1000, class_weight="balanced", random_state=42)),
        ])
        lr.fit(X_ma[tr], y_ma[tr])
        p_lr_ma[te] = lr.predict_proba(X_ma[te])[:, 1]
    for i, r in enumerate(may_active):
        r["lr_ma"] = float(p_lr_ma[i])
        r["lr_ma_x_val"] = float(p_lr_ma[i]) * float(r["total_val_f"])
        r["value_only"] = float(r["total_val_f"])
        # Bigger Apr->May drop ranks higher (negate mom; if mom_raw is None, treat as 0.0 change)
        r["drop_only"] = -(float(r["mom_raw"]) if r["mom_raw"] is not None else 0.0)

    def rev_share_subset(rows: list[dict], key: str, k: int) -> float:
        by_b: dict[str, list[dict]] = defaultdict(list)
        for r in rows:
            by_b[r["bdm_code"]].append(r)
        picked = sum(
            sum(x["rev_drop_val"] for x in sorted(g, key=lambda z: (-float(z[key]), z["outlet_code"]))[:k])
            for g in by_b.values()
        )
        total = sum(r["rev_drop_val"] for r in rows)
        return picked / total * 100.0 if total else 0.0

    def top_k_hit_count(rows: list[dict], key: str, target_key: str, k: int) -> tuple[int, int]:
        by_b: dict[str, list[dict]] = defaultdict(list)
        for r in rows:
            by_b[r["bdm_code"]].append(r)
        hits = 0
        slots = 0
        for g in by_b.values():
            top_k = sorted(g, key=lambda z: (-float(z[key]), z["outlet_code"]))[: min(k, len(g))]
            hits += sum(int(x[target_key]) for x in top_k)
            slots += len(top_k)
        return hits, slots

    # Random top-5 benchmark (1000 seeded draws of 5 outlets per BDM)
    rng = np.random.default_rng(42)
    by_b_ma: dict[str, list[dict]] = defaultdict(list)
    for r in may_active:
        by_b_ma[r["bdm_code"]].append(r)
    tot_drop_ma = sum(r["rev_drop_val"] for r in may_active)
    rand_p5_list = []
    rand_rev_list = []
    for _ in range(1000):
        bdm_ps = []
        picked_rev = 0.0
        for g in by_b_ma.values():
            k_take = min(5, len(g))
            idxs = rng.choice(len(g), size=k_take, replace=False)
            bdm_ps.append(sum(g[j]["y_drop50"] for j in idxs) / k_take)
            picked_rev += sum(g[j]["rev_drop_val"] for j in idxs)
        rand_p5_list.append(mean(bdm_ps))
        rand_rev_list.append(picked_rev / tot_drop_ma * 100.0 if tot_drop_ma else 0.0)

    def summarize_ma(key: str) -> dict:
        hits, slots = top_k_hit_count(may_active, key, "y_drop50", 5)
        return {
            "p@5": round(precision_at_k_by_bdm(may_active, key, "y_drop50", 5), 3),
            "hits_top5": hits,
            "slots_top5": slots,
            "p@10": round(precision_at_k_by_bdm(may_active, key, "y_drop50", 10), 3),
            "auc": round(float(roc_auc_score(y_ma, [r[key] for r in may_active])), 3),
            "lost_rev_captured_top5_pct": round(rev_share_subset(may_active, key, 5), 1),
        }

    may_active_summary = {
        "sample_size": len(may_active),
        "positives_y_drop50": int(y_ma.sum()),
        "base_rate_pct": round(float(y_ma.mean()) * 100, 1),
        "total_lost_rev_rs": int(round(tot_drop_ma)),
        "random_top5_1000_draws": {
            "p@5": round(float(mean(rand_p5_list)), 3),
            "auc": 0.500,
            "lost_rev_captured_top5_pct": round(float(mean(rand_rev_list)), 1),
        },
        "value_only": summarize_ma("value_only"),
        "last_month_drop_only": summarize_ma("drop_only"),
        "baseline": summarize_ma("baseline_score"),
        "logistic_regression": summarize_ma("lr_ma"),
        "logistic_prob_x_value": summarize_ma("lr_ma_x_val"),
    }

    # Print logistic coefficients on full sample for interpretability inspection
    lr_full = Pipeline([
        ("scaler", StandardScaler()),
        ("clf", LogisticRegression(C=0.5, max_iter=1000, class_weight="balanced", random_state=42)),
    ])
    y_main = np.array([r["y_drop50"] for r in dataset], dtype=int)
    lr_full.fit(X, y_main)
    coefs = {c: round(float(w), 3) for c, w in zip(feat_cols, lr_full.named_steps["clf"].coef_[0])}
    out = {
        "feature_cols": feat_cols,
        "lr_full_coefs_y_drop50": coefs,
        "results": results,
        "may_active_only_y_drop50": may_active_summary,
    }
    (CLEAN / "backtest_results.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
