"""Deep-dive read-only diagnostics on anomalies found in profile_raw.py."""
from __future__ import annotations

import csv
import math
import re
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

RAW = Path("data/raw")
TOWN_MAP = {
    "madras": "Chennai", "chennai": "Chennai",
    "cbe": "Coimbatore", "coimbatore": "Coimbatore",
    "tiruppur": "Tirupur", "tirupur": "Tirupur",
    "tiruchirappalli": "Trichy", "tiruchirapalli": "Trichy", "trichy": "Trichy",
    "karur": "Karur",
    "madurai": "Madurai", "mdu": "Madurai",
    "vellore": "Vellore",
    "thanjavur": "Thanjavur", "tanjore": "Thanjavur",
    "dindigul": "Dindigul",
    "tirunelveli": "Tirunelveli", "nellai": "Tirunelveli",
    "erode": "Erode",
    "salem": "Salem",
}


def read_csv(name: str) -> list[dict[str, str]]:
    with (RAW / name).open("r", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = math.radians(lat2 - lat1), math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def norm_town(s: str) -> str:
    return TOWN_MAP[s.strip().lower()]


def parse_dt(s: str) -> datetime:
    s = s.strip()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
        return datetime.strptime(s, "%Y-%m-%d")
    return datetime.strptime(s, "%d/%m/%Y")


def main() -> None:
    bdms = read_csv("bdms.csv")
    outlets = read_csv("outlets.csv")
    billing = read_csv("billing-monthly.csv")
    visits = read_csv("visit-log.csv")

    omap = {r["Outlet Code"]: r for r in outlets}
    otown = {r["Outlet Code"]: norm_town(r["Town"]) for r in outlets}
    bterr = {r["BDM Code"]: r["Territory"] for r in bdms}
    t2b = {r["Territory"]: r["BDM Code"] for r in bdms}

    bval = defaultdict(float)
    bmos = defaultdict(list)
    for r in billing:
        bval[r["Outlet Code"]] += float(r["Value"])
        if float(r["Units"]) > 0:
            bmos[r["Outlet Code"]].append(r["Month"])

    print("--- 1. ZERO-UNIT BILLING ROWS ---")
    zeros = [r for r in billing if float(r["Units"]) == 0 or float(r["Value"]) == 0]
    print(f"Count: {len(zeros)}, by month: {Counter(r['Month'] for r in zeros)}")
    print("Sample 10:", zeros[:10])
    # Check if zero rows are both units==0 AND value==0
    print("Both zero:", sum(1 for r in zeros if float(r["Units"]) == 0 and float(r["Value"]) == 0))

    print("\n--- 2. OA0798..OA0820 INSPECT ---")
    tail = [r for r in outlets if int(r["Outlet Code"][2:]) >= 795]
    for r in tail:
        oc = r["Outlet Code"]
        print(f"  {oc} | {r['Outlet Name']!r:35} | {norm_town(r['Town']):11} | {r['Owner Name']:18} | lat={r['Latitude']} lng={r['Longitude']} | status={r['Status']!r} | billed={bval[oc]:.0f}")

    print("\n--- 3. MADURAI CLOSEST PAIRS (up to 1000m) ---")
    mdu = [(r["Outlet Code"], float(r["Latitude"]), float(r["Longitude"]), r["Outlet Name"]) for r in outlets if norm_town(r["Town"]) == "Madurai" and r["Latitude"].strip()]
    mpairs = []
    for i in range(len(mdu)):
        for j in range(i + 1, len(mdu)):
            d = haversine_m(mdu[i][1], mdu[i][2], mdu[j][1], mdu[j][2])
            if d <= 1000:
                mpairs.append((round(d, 1), mdu[i][0], mdu[i][3], mdu[j][0], mdu[j][3]))
    print(f"Madurai outlets with coords: {len(mdu)}, pairs <= 1000m: {len(mpairs)}")
    for p in sorted(mpairs):
        print(" ", p)

    print("\n--- 3b. ALL PAIRS <= 50m WITH EXACT DISTANCES & PHONE/OWNER MATCH ---")
    vcoords = [(r["Outlet Code"], float(r["Latitude"]), float(r["Longitude"])) for r in outlets if r["Latitude"].strip()]
    p50 = []
    for i in range(len(vcoords)):
        for j in range(i + 1, len(vcoords)):
            d = haversine_m(vcoords[i][1], vcoords[i][2], vcoords[j][1], vcoords[j][2])
            if d <= 50:
                c1, c2 = vcoords[i][0], vcoords[j][0]
                r1, r2 = omap[c1], omap[c2]
                same_owner = r1["Owner Name"].strip().lower() == r2["Owner Name"].strip().lower()
                same_phone = r1["Phone"].strip() == r2["Phone"].strip()
                p50.append((round(d, 1), otown[c1], c1, r1["Outlet Name"], c2, r2["Outlet Name"], f"same_owner={same_owner}", f"same_phone={same_phone}", f"b1={bval[c1]:.0f}", f"b2={bval[c2]:.0f}"))
    print(f"Pairs <= 50m: {len(p50)}")
    for p in sorted(p50, key=lambda x: (x[1], x[0])):
        print(" ", p)

    print("\n--- 4. CHECK 0-VISIT OUTLET ---")
    visited = {r["Outlet Code"] for r in visits}
    unv = sorted(set(omap) - visited)
    for oc in unv:
        print(" ", omap[oc], "billed=", bval[oc])

    print("\n--- 5. CHECK CORRECTED OFF-TERRITORY VISITS (after Mdu/Tanjore/Nellai mapping) ---")
    off_by_bdm = Counter()
    off_by_outlet = defaultdict(Counter)
    for r in visits:
        oc, bc = r["Outlet Code"], r["BDM Code"]
        if otown[oc] != bterr[bc]:
            off_by_bdm[bc] += 1
            off_by_outlet[oc][bc] += 1
    print(f"Total off-territory visits: {sum(off_by_bdm.values())} across {len(off_by_outlet)} outlets")
    print("Off-territory visits by BDM:", dict(sorted(off_by_bdm.items())))
    print("Off-territory visits per outlet (all):")
    for oc, cnt in sorted(off_by_outlet.items(), key=lambda x: (-sum(x[1].values()), x[0])):
        v_all = Counter(r["BDM Code"] for r in visits if r["Outlet Code"] == oc)
        print(f"  {oc} ({otown[oc]}, terr_bdm={t2b[otown[oc]]}, status={omap[oc]['Status']!r}, billed={bval[oc]:.0f}, bmos={len(bmos[oc])}): all_visits={dict(v_all)}")

    print("\n--- 5b. MULTI-BDM OUTLETS COUNT ---")
    mbdm = defaultdict(Counter)
    for r in visits:
        mbdm[r["Outlet Code"]][r["BDM Code"]] += 1
    multi = {oc: dict(c) for oc, c in mbdm.items() if len(c) > 1}
    print(f"Outlets visited by >1 BDM: {len(multi)}")
    print(f"Outlets where modal visiting BDM != territory BDM (AFTER fixing Mdu/Tanjore/Nellai): {sum(1 for oc, c in mbdm.items() if c.most_common(1)[0][0] != t2b[otown[oc]])}")
    # Check count of visits >= 13 in multi
    has_13 = sum(1 for oc, c in multi.items() if any(v >= 12 for b, v in c.items() if b != t2b[otown[oc]]))
    print(f"Multi-BDM outlets with >=12 off-territory visits by one BDM: {has_13}")

    print("\n--- 6. NIGHT VISITS (hour < 8 or hour >= 20) ---")
    nights = []
    for r in visits:
        ci = r["Check In"].strip()
        if ci and (int(ci.split(":")[0]) < 8 or int(ci.split(":")[0]) >= 20):
            nights.append((r["Visit ID"], r["BDM Code"], r["Outlet Code"], r["Visit Date"], ci, r["Duration (mins)"], r["Purpose"], r["Remarks"]))
    print(f"Total night visits (hr<8 or hr>=20): {len(nights)}, by hour: {Counter(int(x[4].split(':')[0]) for x in nights)}")
    for x in nights[:15]:
        print(" ", x)
    # Check evening 18:xx too
    ev18 = [r for r in visits if r["Check In"].strip().startswith("18:")]
    print(f"18:xx visits: {len(ev18)}")

    print("\n--- 7. DUPLICATE (BDM, OUTLET, PARSED_DATE) ANALYSIS ---")
    grp = defaultdict(list)
    for r in visits:
        dt = parse_dt(r["Visit Date"]).strftime("%Y-%m-%d")
        grp[(r["BDM Code"], r["Outlet Code"], dt)].append(r)
    dups = [v for v in grp.values() if len(v) > 1]
    print(f"Groups with >1 visit: {len(dups)}, total rows in dup groups: {sum(len(v) for v in dups)}, extra rows: {sum(len(v)-1 for v in dups)}")
    same_ci = sum(1 for v in dups if len({x["Check In"] for x in v}) == 1)
    same_dur = sum(1 for v in dups if len({x["Duration (mins)"] for x in v}) == 1)
    same_purp = sum(1 for v in dups if len({x["Purpose"] for x in v}) == 1)
    same_rem = sum(1 for v in dups if len({x["Remarks"] for x in v}) == 1)
    print(f"Among dup groups: same CheckIn={same_ci}, same Duration={same_dur}, same Purpose={same_purp}, same Remarks={same_rem}")
    print("Sample 5 dup groups:")
    for v in dups[:5]:
        for x in v:
            print("  ", x["Visit ID"], x["BDM Code"], x["Outlet Code"], x["Visit Date"], x["Check In"], repr(x["Duration (mins)"]), repr(x["Purpose"]), repr(x["Remarks"]))
        print("   ---")

    print("\n--- 8. CHECK BURSTS (<=5m) & ROUND TIMES BY BDM ---")
    by_bdm_day = defaultdict(list)
    for r in visits:
        by_bdm_day[(r["BDM Code"], parse_dt(r["Visit Date"]).date())].append(r)
    print(f"Multi-town BDM-days (AFTER fixing Mdu/Tanjore/Nellai): {sum(1 for (bc, d), rows in by_bdm_day.items() if len({otown[x['Outlet Code']] for x in rows}) > 1)}")
    for bc in sorted(bterr):
        mt = sum(1 for (b, d), rows in by_bdm_day.items() if b == bc and len({otown[x["Outlet Code"]] for x in rows}) > 1)
        off = off_by_bdm[bc]
        print(f"  {bc} ({bterr[bc]:11}): off_terr_visits={off:3d}, multi_town_days={mt:2d}")

    print("\n--- 9. CHECK CREDIT DAYS & OUTLET TYPE VS BILLING/BEHAVIOR ---")
    by_type = defaultdict(list)
    for r in outlets:
        oc = r["Outlet Code"]
        by_type[r["Type"]].append((oc, bval[oc], len(bmos[oc]), r["Credit Days"].strip()))
    for t, items in sorted(by_type.items()):
        billed = [x for x in items if x[1] > 0]
        print(f"  {t:18}: n={len(items):3d}, ever_billed={len(billed):3d} ({len(billed)/len(items)*100:.1f}%), avg_val_per_billed=Rs {sum(x[1] for x in billed)/len(billed)/1e5:.1f}L, credit={dict(Counter(x[3] or 'BLANK' for x in items))}")

    print("\n--- 10. CHECK OUTLET BILLING PERSISTENCE (MONTHS BILLED >0) ---")
    mb_dist = Counter(len(bmos[r["Outlet Code"]]) for r in outlets)
    print("Distinct positive-billing months per outlet:", sorted(mb_dist.items()))

    print("\n--- 11. CHECK V00002 & ITS OUTLET OA0662 ---")
    print("V00002:", [r for r in visits if r["Visit ID"] == "V00002"])
    print("OA0662:", omap["OA0662"])
    print("OA0662 billing:", [r for r in billing if r["Outlet Code"] == "OA0662"])
    print("OA0662 visits:", [(r["Visit ID"], r["BDM Code"], r["Visit Date"], r["Check In"], r["Duration (mins)"], r["Purpose"], r["Remarks"]) for r in visits if r["Outlet Code"] == "OA0662"])


if __name__ == "__main__":
    main()
