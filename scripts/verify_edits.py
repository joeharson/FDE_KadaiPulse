"""Verify Phase 1 review edits against data/clean/."""
from __future__ import annotations

import csv
import math
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean, median

CLEAN = Path("data/clean")


def read_csv(name: str) -> list[dict[str, str]]:
    with (CLEAN / name).open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def pearson(xs: list[float], ys: list[float]) -> float:
    mx, my = mean(xs), mean(ys)
    num = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    den = math.sqrt(sum((x - mx) ** 2 for x in xs) * sum((y - my) ** 2 for y in ys))
    return num / den if den else 0.0


def rank_avg(vals: list[float]) -> list[float]:
    idx = sorted(range(len(vals)), key=lambda i: vals[i])
    ranks = [0.0] * len(vals)
    i = 0
    while i < len(vals):
        j = i
        while j < len(vals) and vals[idx[j]] == vals[idx[i]]:
            j += 1
        avg = (i + j - 1) / 2.0 + 1.0
        for k in range(i, j):
            ranks[idx[k]] = avg
        i = j
    return ranks


def main() -> None:
    outlets = read_csv("outlets_clean.csv")
    billing = read_csv("billing_clean.csv")
    visits = read_csv("visits_clean.csv")

    # 1a. Positive-unit July status vs billing
    july_pos = {r["outlet_code"] for r in billing if r["month"] == "2026-07" and int(r["units"]) > 0}
    ever_pos = {r["outlet_code"] for r in billing if int(r["units"]) > 0}
    print(f"=== 1a. STATUS VS POSITIVE BILLING (JULY POS TOTAL = {len(july_pos)}) ===")
    st: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0])
    for o in outlets:
        s = o["status_clean"] or "(blank)"
        oc = o["outlet_code"]
        st[s][0] += 1
        if oc in ever_pos:
            st[s][1] += 1
        if oc in july_pos:
            st[s][2] += 1
    for s, (tot, ev, jl) in sorted(st.items(), key=lambda x: -x[1][0]):
        print(f"  {s:10}: total={tot:3d}, ever_pos={ev:3d} ({ev/tot*100:.1f}%), july_pos={jl:3d} ({jl/tot*100:.1f}%)")
    print("  SUM check:", sum(x[0] for x in st.values()), sum(x[1] for x in st.values()), sum(x[2] for x in st.values()))

    # 1b. Mean visits/day check
    bdm_day_all = Counter((v["bdm_code"], v["visit_date_clean"]) for v in visits if v["visit_date_clean"])
    bdm_day_ci = Counter(
        (v["bdm_code"], v["visit_date_clean"])
        for v in visits
        if v["visit_date_clean"] and v["check_in_missing"] == "0"
    )
    bdm_day_nb = Counter(
        (v["bdm_code"], v["visit_date_clean"])
        for v in visits
        if v["visit_date_clean"] and v["is_off_territory_burst"] == "0"
    )
    print("\n=== 1b. VISITS PER BDM-DAY ===")
    for lbl, c in [
        ("ALL visits (5904)", bdm_day_all),
        ("Non-blank check-in (5890)", bdm_day_ci),
        ("Excl 260 bursts (5644)", bdm_day_nb),
    ]:
        vals = list(c.values())
        print(f"  {lbl:26}: BDM-days={len(vals)}, total={sum(vals)}, mean={mean(vals):.4f}, median={median(vals)}, min={min(vals)}, max={max(vals)}")

    # 2a. Top 15 most-visited outlets & burst overlap
    bval: dict[str, float] = defaultdict(float)
    for r in billing:
        bval[r["outlet_code"]] += float(r["value"])
    vc_all = Counter(v["outlet_code"] for v in visits)
    vc_nb = Counter(v["outlet_code"] for v in visits if v["is_off_territory_burst"] == "0")
    burst_outlets = {v["outlet_code"] for v in visits if v["is_off_territory_burst"] == "1"}
    print("\n=== 2a. TOP 15 MOST-VISITED OUTLETS (RAW) ===")
    top15 = sorted(outlets, key=lambda o: (-vc_all[o["outlet_code"]], o["outlet_code"]))[:15]
    in_burst = 0
    for o in top15:
        oc = o["outlet_code"]
        ib = oc in burst_outlets
        if ib:
            in_burst += 1
        print(f"  {oc}: raw_v={vc_all[oc]:2d}, nb_v={vc_nb[oc]:2d}, burst_outlet={str(ib):5}, val={bval[oc]:,.0f}")
    print(f"Burst outlets in top 15 most-visited: {in_burst}/15 (total burst outlets: {len(burst_outlets)})")

    # Also check top 15 non-burst!
    top15_nb = sorted(outlets, key=lambda o: (-vc_nb[o["outlet_code"]], o["outlet_code"]))[:10]
    print("  Top 10 most-visited AFTER excluding 260 burst rows:")
    for o in top15_nb:
        oc = o["outlet_code"]
        print(f"    {oc}: nb_v={vc_nb[oc]:2d}, val={bval[oc]:,.0f}")

    # 2b. Visit count vs 6-mo value correlation
    print("\n=== 2b. CORRELATION: VISIT COUNT VS 6-MO VALUE ===")
    for subset_name, outs in [
        ("ALL 820 outlets", outlets),
        ("BILLED 492 outlets", [o for o in outlets if bval[o["outlet_code"]] > 0]),
    ]:
        ys = [bval[o["outlet_code"]] for o in outs]
        for lbl, vc in [("raw visits", vc_all), ("excl 260 bursts", vc_nb)]:
            xs = [float(vc[o["outlet_code"]]) for o in outs]
            r = pearson(xs, ys)
            rho = pearson(rank_avg(xs), rank_avg(ys))
            print(f"  {subset_name:18} | {lbl:15}: Pearson r={r:+.4f}, Spearman rho={rho:+.4f}")

    # 3. Closed/unavailable vs other visits >=20 min duration
    print("\n=== 3. DURATION >=20 MIN: CLOSED/UNAVAILABLE VS OTHER VISITS ===")
    for lbl, pred in [
        ("Closed/unavailable", lambda v: v["is_closed_or_unavailable"] == "1"),
        ("All other visits", lambda v: v["is_closed_or_unavailable"] == "0"),
        ("Shop closed only", lambda v: "shop closed" in v["remarks_clean"]),
        ("Owner not avail only", lambda v: "owner not available" in v["remarks_clean"]),
        ("ALL visits", lambda v: True),
    ]:
        grp = [v for v in visits if pred(v)]
        nb = [v for v in grp if v["duration_missing"] == "0"]
        ge20 = sum(1 for v in nb if int(v["duration_mins_clean"]) >= 20)
        ge30 = sum(1 for v in nb if int(v["duration_mins_clean"]) >= 30)
        print(
            f"  {lbl:22}: total={len(grp):4d}, non_blank={len(nb):4d}, "
            f">=20m={ge20:4d} ({ge20/len(nb)*100:.1f}%), >=30m={ge30:4d} ({ge30/len(nb)*100:.1f}%)"
        )

    # 4. Madurai no-coord outlets vs shared-pin pair owners
    print("\n=== 4. MADURAI NO-COORD OUTLETS VS SHARED-PIN PAIRS ===")
    mdu_nocoord = [o for o in outlets if o["town_clean"] == "Madurai" and o["coords_flag"] != "valid"]
    pair_codes = {"OA0099", "OA0818", "OA0169", "OA0812"}
    pair_owners = {o["owner_name_clean"].lower() for o in outlets if o["outlet_code"] in pair_codes}
    pair_phones = {o["phone_clean"] for o in outlets if o["outlet_code"] in pair_codes and o["phone_clean"]}
    pair_base_names = {
        o["outlet_name_clean"].lower().replace(" - branch", "").strip()
        for o in outlets
        if o["outlet_code"] in pair_codes
    }
    print(f"Madurai no-coord count: {len(mdu_nocoord)}")
    print(f"Shared-pin pair owners: {sorted(pair_owners)}")
    print(f"Shared-pin pair phones: {sorted(pair_phones)}")
    print(f"Shared-pin pair base names: {sorted(pair_base_names)}")
    matches = []
    for o in mdu_nocoord:
        oc = o["outlet_code"]
        oname = o["outlet_name_clean"]
        owner = o["owner_name_clean"]
        phone = o["phone_clean"]
        om = owner.lower() in pair_owners
        pm = bool(phone and phone in pair_phones)
        nm = oname.lower().replace(" - branch", "").strip() in pair_base_names
        print(f"  {oc} | {oname:26} | owner={owner:18} | phone={phone:10} | owner_m={om} phone_m={pm} name_m={nm}")
        if om or pm or nm:
            matches.append(oc)
    print("Matches:", matches)


if __name__ == "__main__":
    main()
