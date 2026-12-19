"""Verify Phase 2 review fixes (duplicates, owner uniqueness, never-billed ranks)."""
from __future__ import annotations

import csv
import re
from collections import defaultdict
from pathlib import Path

CLEAN = Path("data/clean")


def read_csv(name: str) -> list[dict[str, str]]:
    with (CLEAN / name).open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def norm_name(s: str) -> str:
    s = re.sub(r"\s+", " ", s.strip().lower())
    return re.sub(r"\s*-\s*branch$", "", s).strip()


def main() -> None:
    outlets = read_csv("outlets_clean.csv")
    billing = read_csv("billing_clean.csv")
    rk_rows = read_csv("outlet_priority_ranking.csv")
    bval: dict[str, float] = defaultdict(float)
    for r in billing:
        bval[r["outlet_code"]] += float(r["value"])

    print("=== FIX 3: NAME+PHONE DUPLICATE RULE (OA0798..OA0820 vs earlier) ===")
    tail = [o for o in outlets if int(o["outlet_code"][2:]) >= 798]
    early = [o for o in outlets if int(o["outlet_code"][2:]) < 798]
    found = []
    for t in tail:
        tn, tp = norm_name(t["outlet_name_clean"]), t["phone_clean"]
        for e in early:
            if tn and tp and norm_name(e["outlet_name_clean"]) == tn and e["phone_clean"] == tp:
                found.append((
                    e["outlet_code"], t["outlet_code"], e["town_clean"],
                    e["outlet_name_clean"], t["outlet_name_clean"], tp,
                    e["coords_flag"], t["coords_flag"],
                    int(bval[e["outlet_code"]]), int(bval[t["outlet_code"]]),
                ))
    print(f"Name+phone matches (tail vs earlier): {len(found)}")
    for f in found:
        print(" ", f)

    print("\n=== ALL 23 TAIL OUTLETS OA0798..OA0820 CHECK (same town + 2 of name/phone/owner) ===")
    for t in tail:
        tc = t["outlet_code"]
        tt = t["town_clean"]
        tcf = t["coords_flag"]
        hits = []
        for e in early:
            nm = norm_name(e["outlet_name_clean"]) == norm_name(t["outlet_name_clean"]) and bool(t["outlet_name_clean"])
            ph = bool(t["phone_clean"]) and e["phone_clean"] == t["phone_clean"]
            ow = e["owner_name_clean"].lower() == t["owner_name_clean"].lower()
            tw = e["town_clean"] == tt
            if tw and ((nm and ow) or (nm and ph) or (ow and ph)):
                ec = e["outlet_code"]
                ecf = e["coords_flag"]
                hits.append((ec, f"nm={nm}", f"ph={ph}", f"ow={ow}", f"ec={ecf}", f"tc={tcf}"))
        print(f"  {tc} ({tt:11}, {tcf:7}, b={int(bval[tc]):8d}): {hits}")

    print("\n=== CHECK ALSO NAME+PHONE ACROSS ALL 820 (not just tail) ===")
    by_np: dict[tuple[str, str], list[str]] = defaultdict(list)
    for o in outlets:
        nn = norm_name(o["outlet_name_clean"])
        ph = o["phone_clean"]
        if nn and ph:
            by_np[(nn, ph)].append(o["outlet_code"])
    all_np = {k: v for k, v in by_np.items() if len(v) > 1}
    print(f"All (norm_name, clean_phone) groups with >1 outlet: {len(all_np)}")
    for k, v in sorted(all_np.items()):
        print(" ", k, v)

    print("\n=== FIX 4: OWNER NAME UNIQUENESS ===")
    by_owner: dict[str, list[dict[str, str]]] = defaultdict(list)
    for o in outlets:
        by_owner[o["owner_name_clean"].lower()].append(o)
    dup_owners = {k: v for k, v in by_owner.items() if len(v) > 1}
    print(f"Unique owners: {len(by_owner)} across {len(outlets)} outlets; non-unique owner names: {len(dup_owners)}")
    rk = [o for o in outlets if o["owner_name_clean"].lower() == "ravi krishnan"]
    rk_towns = len({o["town_clean"] for o in rk})
    print(f"Ravi Krishnan: {len(rk)} outlets across {rk_towns} towns ->", [(o["outlet_code"], o["town_clean"], o["outlet_name_clean"]) for o in rk])
    # Also check same-town repeated owners
    same_town_dup = 0
    for ow, grp in dup_owners.items():
        if len({o["town_clean"] for o in grp}) < len(grp):
            same_town_dup += 1
    print(f"Owner names appearing >1 time inside the SAME town: {same_town_dup}")
    top_ow = sorted(dup_owners.items(), key=lambda x: -len(x[1]))[:5]
    print("Top 5 repeated owner names:", [(k, len(v), len({o["town_clean"] for o in v})) for k, v in top_ow])

    print("\n=== FIX 5: NEVER-BILLED OUTLETS IN RANKING (800 entries) ===")
    nb = [r for r in rk_rows if r["score_bucket"] == "never_billed"]
    billed_r = [r for r in rk_rows if r["score_bucket"] != "never_billed"]
    nb_scores = [float(r["priority_score"]) for r in nb]
    b_scores = [float(r["priority_score"]) for r in billed_r]
    print(f"Never-billed entries: {len(nb)} (scores min={min(nb_scores)}, max={max(nb_scores)})")
    print(f"Billed entries:       {len(billed_r)} (scores min={min(b_scores)}, max={max(b_scores)})")
    for bc in sorted({r["bdm_code"] for r in rk_rows}):
        g = [r for r in rk_rows if r["bdm_code"] == bc]
        nb_ranks = [int(r["rank_in_bdm"]) for r in g if r["score_bucket"] == "never_billed"]
        b_max = max(int(r["rank_in_bdm"]) for r in g if r["score_bucket"] != "never_billed")
        print(f"  {bc}: total={len(g)}, billed=1..{b_max}, never_billed={min(nb_ranks)}..{max(nb_ranks)} ({len(nb_ranks)} outlets)")

    print("\n=== CHECK OUTLETS MISSING PHONE OR NAME (for Phase 3 offline/UI design) ===")
    no_phone = sum(1 for o in outlets if not o["phone_clean"])
    no_name = sum(1 for o in outlets if o["outlet_name_missing"] == "1")
    no_coords = sum(1 for o in outlets if o["coords_flag"] != "valid")
    no_credit = sum(1 for o in outlets if o["credit_days_flag"] == "missing")
    print(f"no_phone={no_phone}, no_name={no_name}, no_coords={no_coords}, no_credit={no_credit}")
    max_owner_len = max(len(o["owner_name_clean"]) for o in outlets)
    max_name_len = max(len(o["outlet_name_clean"]) for o in outlets)
    print(f"max_owner_len={max_owner_len}, max_name_len={max_name_len}")


if __name__ == "__main__":
    main()
