"""Read-only profiler and hypothesis tester for data/raw/*.csv.

Never modifies any file in data/raw/.
"""
from __future__ import annotations

import csv
import math
import re
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from statistics import mean, median

RAW_DIR = Path("data/raw")


def read_csv(name: str) -> list[dict[str, str]]:
    path = RAW_DIR / name
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371000.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dl / 2) ** 2
    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def classify_date_pattern(s: str) -> str:
    s = s.strip()
    if not s:
        return "BLANK"
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
        return "YYYY-MM-DD"
    if re.fullmatch(r"\d{2}/\d{2}/\d{4}", s):
        return "NN/NN/YYYY"
    if re.fullmatch(r"\d{1,2}/\d{1,2}/\d{4}", s):
        return "N/N/YYYY"
    if re.fullmatch(r"\d{2}-\d{2}-\d{4}", s):
        return "NN-NN-YYYY"
    if re.fullmatch(r"\d{1,2}-[A-Za-z]{3}-\d{2}", s):
        return "DD-Mon-YY"
    if re.fullmatch(r"\d{1,2}-[A-Za-z]{3}-\d{4}", s):
        return "DD-Mon-YYYY"
    if re.fullmatch(r"\d{1,2} [A-Za-z]{3} \d{4}", s):
        return "DD Mon YYYY"
    return f"OTHER:{s}"


def check_slash_date_order(values: list[str], sep: str = "/") -> dict[str, int]:
    first_gt_12 = 0
    second_gt_12 = 0
    both_le_12 = 0
    both_gt_12 = 0
    for v in values:
        v = v.strip()
        m = re.fullmatch(rf"(\d{{1,2}}){re.escape(sep)}(\d{{1,2}}){re.escape(sep)}(\d{{4}})", v)
        if not m:
            continue
        a, b = int(m.group(1)), int(m.group(2))
        if a > 12 and b > 12:
            both_gt_12 += 1
        elif a > 12:
            first_gt_12 += 1
        elif b > 12:
            second_gt_12 += 1
        else:
            both_le_12 += 1
    return {
        "first_gt_12_implies_DMY": first_gt_12,
        "second_gt_12_implies_MDY": second_gt_12,
        "both_le_12_ambiguous": both_le_12,
        "both_gt_12_invalid": both_gt_12,
    }


def parse_date_dmy_assumed(s: str) -> tuple[datetime | None, str]:
    s = s.strip()
    if not s:
        return None, "blank"
    for fmt, tag in [
        ("%Y-%m-%d", "iso"),
        ("%d/%m/%Y", "dmy_slash"),
        ("%d-%m-%Y", "dmy_dash"),
        ("%d-%b-%y", "d_mon_yy"),
        ("%d-%b-%Y", "d_mon_yyyy"),
        ("%d %b %Y", "d_mon_yyyy_space"),
    ]:
        try:
            dt = datetime.strptime(s, fmt)
            return dt, tag
        except ValueError:
            pass
    # Try mdy if dmy fails
    for fmt, tag in [("%m/%d/%Y", "mdy_slash"), ("%m-%d-%Y", "mdy_dash")]:
        try:
            dt = datetime.strptime(s, fmt)
            return dt, tag
        except ValueError:
            pass
    return None, f"unparsed:{s}"


def normalize_town_draft(t: str) -> str:
    k = re.sub(r"\s+", " ", t.strip().lower())
    mapping = {
        "madras": "Chennai",
        "chennai": "Chennai",
        "cbe": "Coimbatore",
        "coimbatore": "Coimbatore",
        "tiruppur": "Tirupur",
        "tirupur": "Tirupur",
        "tiruchirappalli": "Trichy",
        "tiruchirapalli": "Trichy",
        "trichy": "Trichy",
        "karur": "Karur",
        "madurai": "Madurai",
        "vellore": "Vellore",
        "thanjavur": "Thanjavur",
        "tanjore": "Thanjavur",
        "dindigul": "Dindigul",
        "tirunelveli": "Tirunelveli",
        "nellai": "Tirunelveli",
        "erode": "Erode",
        "salem": "Salem",
        "tuticorin": "Thoothukudi",
        "thoothukudi": "Thoothukudi",
    }
    return mapping.get(k, t.strip().title())


def classify_phone(p: str) -> str:
    s = p.strip()
    if not s:
        return "BLANK"
    if s == "0":
        return "ZERO"
    if re.fullmatch(r"\d{10}", s):
        return "10_DIGITS"
    if re.fullmatch(r"91\d{10}", s):
        return "91_10_DIGITS"
    if re.fullmatch(r"\+91 \d{5} \d{5}", s):
        return "+91_5_5"
    if re.fullmatch(r"\+91[\s-]?\d{10}", s):
        return "+91_10"
    if re.fullmatch(r"\d{5}-\d{5}", s):
        return "5-5_DASH"
    if re.fullmatch(r"0\d{10}", s):
        return "0_10_DIGITS"
    return f"OTHER:{s}"


def main() -> None:
    bdms = read_csv("bdms.csv")
    outlets = read_csv("outlets.csv")
    billing = read_csv("billing-monthly.csv")
    visits = read_csv("visit-log.csv")

    print("=" * 80)
    print("1. BASIC ROW COUNTS & COLUMNS")
    print("=" * 80)
    for name, rows in [
        ("bdms.csv", bdms),
        ("outlets.csv", outlets),
        ("billing-monthly.csv", billing),
        ("visit-log.csv", visits),
    ]:
        cols = list(rows[0].keys()) if rows else []
        print(f"\n{name}: {len(rows)} rows, {len(cols)} cols -> {cols}")
        if rows:
            print("  Null/blank counts:")
            for c in cols:
                n_blank = sum(1 for r in rows if not r[c].strip())
                n_ws = sum(1 for r in rows if r[c] != r[c].strip())
                if n_blank or n_ws:
                    print(f"    {c}: {n_blank} blank ({n_blank/len(rows)*100:.1f}%), {n_ws} leading/trailing ws")

    print("\n" + "=" * 80)
    print("2. BDMS.CSV DETAIL")
    print("=" * 80)
    print(f"Unique BDM Codes: {len({r['BDM Code'].strip() for r in bdms})}")
    print(f"Territories: {[r['Territory'] for r in bdms]}")
    print("BDM Phone patterns:", Counter(classify_phone(r["Phone"]) for r in bdms))
    print("BDM Joined date patterns:", Counter(classify_date_pattern(r["Joined"]) for r in bdms))

    print("\n" + "=" * 80)
    print("3. OUTLETS.CSV PROFILE")
    print("=" * 80)
    outlet_codes = [r["Outlet Code"].strip() for r in outlets]
    outlet_code_counts = Counter(outlet_codes)
    dup_outlet_codes = {k: v for k, v in outlet_code_counts.items() if v > 1}
    print(f"Unique Outlet Codes: {len(outlet_code_counts)}, duplicate codes: {dup_outlet_codes}")
    print("\nExact raw Type counts:")
    for k, v in Counter(r["Type"] for r in outlets).most_common():
        print(f"  {repr(k)}: {v}")
    print("\nExact raw Town counts:")
    for k, v in sorted(Counter(r["Town"] for r in outlets).items(), key=lambda x: (-x[1], x[0])):
        print(f"  {repr(k)}: {v}")
    print("\nNormalized Town counts (draft):")
    for k, v in Counter(normalize_town_draft(r["Town"]) for r in outlets).most_common():
        print(f"  {k}: {v}")
    print("\nExact raw Status counts:")
    for k, v in Counter(r["Status"] for r in outlets).most_common():
        print(f"  {repr(k)}: {v}")
    print("\nExact raw Credit Days counts:")
    for k, v in Counter(r["Credit Days"] for r in outlets).most_common():
        print(f"  {repr(k)}: {v}")
    print("\nOnboarded date patterns:")
    for k, v in Counter(classify_date_pattern(r["Onboarded"]) for r in outlets).most_common():
        print(f"  {k}: {v}")
    print("  Slash date order evidence:", check_slash_date_order([r["Onboarded"] for r in outlets], "/"))
    print("  Dash date order evidence:", check_slash_date_order([r["Onboarded"] for r in outlets], "-"))
    onb_parsed = [parse_date_dmy_assumed(r["Onboarded"]) for r in outlets]
    onb_unparsed = [tag for dt, tag in onb_parsed if dt is None]
    onb_dates = [dt for dt, _ in onb_parsed if dt is not None]
    print(f"  Onboarded parse tags: {Counter(tag for _, tag in onb_parsed)}")
    print(f"  Onboarded range (DMY assumed): {min(onb_dates).date()} .. {max(onb_dates).date()}")
    if onb_unparsed:
        print(f"  Unparsed sample: {onb_unparsed[:10]}")

    print("\nPhone patterns:")
    for k, v in Counter(classify_phone(r["Phone"]) for r in outlets).most_common():
        print(f"  {k}: {v}")

    # Coordinates check
    no_lat = sum(1 for r in outlets if not r["Latitude"].strip())
    no_lng = sum(1 for r in outlets if not r["Longitude"].strip())
    bad_coord = []
    valid_coords = []
    zero_coord = 0
    for r in outlets:
        la, lo = r["Latitude"].strip(), r["Longitude"].strip()
        if not la or not lo:
            continue
        try:
            laf, lof = float(la), float(lo)
            if laf == 0 or lof == 0:
                zero_coord += 1
            elif not (7.5 <= laf <= 14.0 and 76.0 <= lof <= 81.0):
                bad_coord.append((r["Outlet Code"], r["Town"], laf, lof))
            else:
                valid_coords.append((r["Outlet Code"], normalize_town_draft(r["Town"]), laf, lof))
        except ValueError:
            bad_coord.append((r["Outlet Code"], r["Town"], la, lo))
    print(f"\nCoordinates: missing lat={no_lat}, missing lng={no_lng}, zero={zero_coord}, outside TN box={len(bad_coord)}, valid={len(valid_coords)}")
    if bad_coord:
        print("  Outside TN box / unparseable:", bad_coord[:10])
    # Exact duplicate names / owner+town
    dup_names = [(k, v) for k, v in Counter((r["Outlet Name"].strip().lower(), normalize_town_draft(r["Town"])) for r in outlets).items() if v > 1]
    print(f"Duplicate (Outlet Name lower, Norm Town) pairs: {len(dup_names)}, top 10: {dup_names[:10]}")
    # Duplicate raw exact rows
    print(f"Exact duplicate rows in outlets.csv: {len(outlets) - len({tuple(r.values()) for r in outlets})}")
    # Check "- Branch" outlets
    branch_outlets = [r for r in outlets if "branch" in r["Outlet Name"].lower()]
    print(f"Outlets with 'branch' in name: {len(branch_outlets)}")

    print("\n" + "=" * 80)
    print("4. BILLING-MONTHLY.CSV PROFILE")
    print("=" * 80)
    months = Counter(r["Month"].strip() for r in billing)
    print("Months:", sorted(months.items()))
    bill_keys = Counter((r["Outlet Code"].strip(), r["Month"].strip()) for r in billing)
    dup_bill_keys = {k: v for k, v in bill_keys.items() if v > 1}
    print(f"Unique (Outlet Code, Month) pairs: {len(bill_keys)}, duplicate keys: {len(dup_bill_keys)}")
    if dup_bill_keys:
        print("  Sample dup billing keys:", list(dup_bill_keys.items())[:10])
    print(f"Exact duplicate rows in billing: {len(billing) - len({tuple(r.values()) for r in billing})}")

    units_list = []
    values_list = []
    avg_prices = []
    non_pos_units = 0
    non_pos_val = 0
    price_outliers = []
    for r in billing:
        try:
            u = float(r["Units"])
            v = float(r["Value"])
        except ValueError:
            price_outliers.append(("PARSE_ERR", r))
            continue
        units_list.append(u)
        values_list.append(v)
        if u <= 0:
            non_pos_units += 1
        if v <= 0:
            non_pos_val += 1
        if u > 0:
            p = v / u
            avg_prices.append(round(p, 2))
            if p < 30000 or p > 200000:
                price_outliers.append((r["Outlet Code"], r["Month"], u, v, p))
    print(f"Units: min={min(units_list)}, median={median(units_list)}, mean={mean(units_list):.2f}, max={max(units_list)}, non_pos={non_pos_units}")
    print(f"Value: min={min(values_list)}, median={median(values_list)}, mean={mean(values_list):.0f}, max={max(values_list)}, sum={sum(values_list):.0f}, non_pos={non_pos_val}")
    print(f"Avg unit price (Value/Units) distribution (top 20 values):")
    for k, v in Counter(avg_prices).most_common(20):
        print(f"  {k}: {v}")
    print(f"Unique avg unit prices: {len(set(avg_prices))}, min={min(avg_prices)}, max={max(avg_prices)}")
    print(f"Unit price outliers (<30k or >200k): {len(price_outliers)}")
    if price_outliers:
        print("  Samples:", price_outliers[:10])

    # Cross-file billing vs outlets
    outlet_set = set(outlet_codes)
    bill_outlets = {r["Outlet Code"].strip() for r in billing}
    orphan_bill = bill_outlets - outlet_set
    never_billed = outlet_set - bill_outlets
    print(f"\nCross-file Billing vs Outlets:")
    print(f"  Outlets in master: {len(outlet_set)}")
    print(f"  Distinct outlets in billing: {len(bill_outlets)}")
    print(f"  Orphan outlets in billing (not in master): {len(orphan_bill)} -> {sorted(orphan_bill)[:20]}")
    print(f"  Master outlets that NEVER billed in 2026-02..07: {len(never_billed)} ({len(never_billed)/len(outlet_set)*100:.1f}%)")
    # Distinct outlets per month
    for m in sorted(months):
        mos = {r["Outlet Code"].strip() for r in billing if r["Month"].strip() == m}
        mval = sum(float(r["Value"]) for r in billing if r["Month"].strip() == m)
        munits = sum(float(r["Units"]) for r in billing if r["Month"].strip() == m)
        print(f"  {m}: {len(mos)} outlets billed, {munits:.0f} units, Rs {mval/1e7:.2f} Cr ({mval:,.0f})")

    # Status vs billing
    billed_by_outlet = defaultdict(list)
    for r in billing:
        billed_by_outlet[r["Outlet Code"].strip()].append(r["Month"].strip())
    print("\nStatus (normalized case) vs Ever Billed vs Billed in 2026-07:")
    by_status = defaultdict(lambda: [0, 0, 0])
    for r in outlets:
        st = r["Status"].strip().title() if r["Status"].strip() else "(BLANK)"
        oc = r["Outlet Code"].strip()
        by_status[st][0] += 1
        if oc in billed_by_outlet:
            by_status[st][1] += 1
        if "2026-07" in billed_by_outlet.get(oc, []):
            by_status[st][2] += 1
    for st, (tot, ever, july) in sorted(by_status.items(), key=lambda x: -x[1][0]):
        print(f"  {st}: total={tot}, ever_billed={ever}, billed_2026-07={july}")

    print("\n" + "=" * 80)
    print("5. VISIT-LOG.CSV PROFILE")
    print("=" * 80)
    visit_ids = Counter(r["Visit ID"].strip() for r in visits)
    dup_vids = {k: v for k, v in visit_ids.items() if v > 1}
    print(f"Unique Visit IDs: {len(visit_ids)}, duplicate Visit IDs: {len(dup_vids)}")
    print(f"Exact duplicate rows in visit-log: {len(visits) - len({tuple(r.values()) for r in visits})}")

    bdm_map = {r["BDM Code"].strip(): r["Name"].strip() for r in bdms}
    outlet_name_map = {r["Outlet Code"].strip(): r["Outlet Name"].strip() for r in outlets}

    orphan_v_bdm = {r["BDM Code"].strip() for r in visits} - set(bdm_map)
    orphan_v_outlet = {r["Outlet Code"].strip() for r in visits} - outlet_set
    bdm_name_mismatch = sum(
        1 for r in visits
        if r["BDM Code"].strip() in bdm_map and r["BDM Name"].strip() != bdm_map[r["BDM Code"].strip()]
    )
    outlet_name_blank = sum(1 for r in visits if not r["Outlet Name"].strip())
    outlet_name_mismatch = sum(
        1 for r in visits
        if r["Outlet Name"].strip()
        and r["Outlet Code"].strip() in outlet_name_map
        and r["Outlet Name"].strip() != outlet_name_map[r["Outlet Code"].strip()]
    )
    print(f"Orphan BDM Codes in visits: {orphan_v_bdm}")
    print(f"Orphan Outlet Codes in visits: {len(orphan_v_outlet)} -> {sorted(orphan_v_outlet)[:20]}")
    print(f"BDM Name mismatches vs bdms.csv: {bdm_name_mismatch}")
    print(f"Outlet Name blank in visits: {outlet_name_blank}")
    print(f"Outlet Name mismatch (stripped) vs outlets.csv: {outlet_name_mismatch}")
    if outlet_name_mismatch:
        mms = []
        for r in visits:
            oc = r["Outlet Code"].strip()
            on = r["Outlet Name"].strip()
            if on and oc in outlet_name_map and on != outlet_name_map[oc]:
                mms.append((r["Visit ID"], oc, on, outlet_name_map[oc]))
        print("  Sample outlet name mismatches:", mms[:5])

    print("\nVisit Date patterns:")
    for k, v in Counter(classify_date_pattern(r["Visit Date"]) for r in visits).most_common():
        print(f"  {k}: {v}")
    print("  Slash date order evidence:", check_slash_date_order([r["Visit Date"] for r in visits], "/"))
    print("  Dash date order evidence:", check_slash_date_order([r["Visit Date"] for r in visits], "-"))

    vdate_parsed = []
    vdate_tags = Counter()
    vmonth_raw_dmy = Counter()
    vmonth_iso_only = Counter()
    vmonth_slash_gt12 = Counter()
    for r in visits:
        dt, tag = parse_date_dmy_assumed(r["Visit Date"])
        vdate_tags[tag] += 1
        vdate_parsed.append((r, dt, tag))
        if dt:
            vmonth_raw_dmy[dt.strftime("%Y-%m")] += 1
            if tag == "iso":
                vmonth_iso_only[dt.strftime("%Y-%m")] += 1
            elif tag == "dmy_slash":
                a = int(r["Visit Date"].strip().split("/")[0])
                if a > 12:
                    vmonth_slash_gt12[dt.strftime("%Y-%m")] += 1
    print(f"  Visit Date parse tags: {dict(vdate_tags)}")
    print("  Visit Month distribution (DMY assumed for slashes):")
    for m in sorted(vmonth_raw_dmy):
        print(f"    {m}: total={vmonth_raw_dmy[m]} (iso={vmonth_iso_only[m]}, slash_day>12={vmonth_slash_gt12[m]})")

    # Also test MDY hypothesis on slashes just to compare!
    vmonth_if_mdy = Counter()
    for r in visits:
        s = r["Visit Date"].strip()
        if re.fullmatch(r"\d{2}/\d{2}/\d{4}", s):
            a, b, y = s.split("/")
            ai, bi = int(a), int(b)
            if ai <= 12:
                vmonth_if_mdy[f"{y}-{ai:02d}"] += 1
    print("  If ambiguous/valid slash dates were parsed as MDY, months would be:")
    for m in sorted(vmonth_if_mdy):
        print(f"    {m}: {vmonth_if_mdy[m]}")

    # Check if V-dates with slash <=12 in non-May-Jul become May-Jul when swapped!
    dmy_outside = 0
    dmy_outside_swapped_into_may_jul = 0
    for r, dt, tag in vdate_parsed:
        if tag == "dmy_slash" and dt is not None:
            if dt.month not in (5, 6, 7):
                dmy_outside += 1
                a, b, _ = [int(x) for x in r["Visit Date"].strip().split("/")]
                if a in (5, 6, 7) and b <= 12:
                    dmy_outside_swapped_into_may_jul += 1
    print(f"  Slash dates with DMY month NOT in May-Jul: {dmy_outside}; of those, if swapped (MDY) month IS in May-Jul: {dmy_outside_swapped_into_may_jul}")

    # Check Check In time patterns
    print("\nCheck In patterns:")
    ci_blank = 0
    ci_hours = Counter()
    ci_round_00 = 0
    ci_round_30 = 0
    ci_round_15 = 0
    ci_other_fmt = []
    for r in visits:
        ci = r["Check In"].strip()
        if not ci:
            ci_blank += 1
            continue
        m = re.fullmatch(r"(\d{1,2}):(\d{2})", ci)
        if not m:
            ci_other_fmt.append(ci)
            continue
        h, mn = int(m.group(1)), int(m.group(2))
        ci_hours[h] += 1
        if mn == 0:
            ci_round_00 += 1
        if mn % 30 == 0:
            ci_round_30 += 1
        if mn % 15 == 0:
            ci_round_15 += 1
    print(f"  Blank check-in: {ci_blank}, other fmt: {len(ci_other_fmt)} -> {ci_other_fmt[:10]}")
    print(f"  Round minutes: :00={ci_round_00}, :00/:30={ci_round_30}, mult-of-15={ci_round_15} (out of {len(visits)-ci_blank})")
    print("  Check-in by hour:", sorted(ci_hours.items()))

    # Duration distribution
    print("\nDuration (mins) profile:")
    durs = []
    dur_blank = 0
    dur_bad = []
    for r in visits:
        d = r["Duration (mins)"].strip()
        if not d:
            dur_blank += 1
            continue
        try:
            durs.append(int(float(d)))
        except ValueError:
            dur_bad.append(d)
    print(f"  Blank: {dur_blank} ({dur_blank/len(visits)*100:.1f}%), non-numeric: {len(dur_bad)} -> {dur_bad[:10]}")
    print(f"  Count: {len(durs)}, min={min(durs)}, median={median(durs)}, mean={mean(durs):.2f}, max={max(durs)}")
    print("  Top 20 durations:", Counter(durs).most_common(20))

    # Purpose & Remarks
    print("\nExact raw Purpose counts:")
    for k, v in Counter(r["Purpose"] for r in visits).most_common():
        print(f"  {repr(k)}: {v}")
    print("\nExact raw Remarks counts (top 25):")
    for k, v in Counter(r["Remarks"] for r in visits).most_common(25):
        print(f"  {repr(k)}: {v}")
    print(f"Unique Remarks values: {len({r['Remarks'] for r in visits})}")

    # Repeated (BDM, Outlet, Date) rows (using DMY assumed date)
    key_raw = Counter((r["BDM Code"].strip(), r["Outlet Code"].strip(), r["Visit Date"].strip()) for r in visits)
    key_parsed = Counter((r["BDM Code"].strip(), r["Outlet Code"].strip(), dt.strftime("%Y-%m-%d") if dt else "UNP") for r, dt, _ in vdate_parsed)
    print(f"\nDuplicate (BDM, Outlet, raw Visit Date) groups: {sum(1 for v in key_raw.values() if v > 1)}, extra rows: {sum(v-1 for v in key_raw.values() if v > 1)}")
    print(f"Duplicate (BDM, Outlet, parsed Visit Date) groups: {sum(1 for v in key_parsed.values() if v > 1)}, extra rows: {sum(v-1 for v in key_parsed.values() if v > 1)}")
    key_outlet_date = Counter((r["Outlet Code"].strip(), dt.strftime("%Y-%m-%d") if dt else "UNP") for r, dt, _ in vdate_parsed)
    print(f"Duplicate (Outlet, parsed Visit Date) groups (any BDM): {sum(1 for v in key_outlet_date.values() if v > 1)}, extra rows: {sum(v-1 for v in key_outlet_date.values() if v > 1)}")

    # Weekday distribution
    wk = Counter()
    for r, dt, _ in vdate_parsed:
        if dt:
            wk[dt.strftime("%a")] += 1
    print("\nVisit weekday (DMY assumed):", dict(wk))
    # Also weekday for ISO-only (unambiguous!)
    wk_iso = Counter(dt.strftime("%a") for r, dt, tag in vdate_parsed if tag == "iso" and dt)
    print("Visit weekday (ISO-only unambiguous):", dict(wk_iso))

    # Closed/not-available remarks vs duration
    print("\nClosed / not-available remarks vs duration:")
    for kw in ["shop closed", "owner not available", "closed", "not available"]:
        rows_kw = [r for r in visits if kw in r["Remarks"].strip().lower()]
        dkw = [int(float(r["Duration (mins)"])) for r in rows_kw if r["Duration (mins)"].strip()]
        ge20 = sum(1 for d in dkw if d >= 20)
        ge30 = sum(1 for d in dkw if d >= 30)
        print(f"  contains {kw!r}: {len(rows_kw)} rows, with dur={len(dkw)}, blank_dur={len(rows_kw)-len(dkw)}, >=20m={ge20}, >=30m={ge30}, dist={Counter(dkw).most_common(10)}")

    print("\n" + "=" * 80)
    print("6. HYPOTHESIS TESTS")
    print("=" * 80)

    # Setup outlet dicts
    outlet_by_code = {r["Outlet Code"].strip(): r for r in outlets}
    outlet_town = {r["Outlet Code"].strip(): normalize_town_draft(r["Town"]) for r in outlets}
    outlet_type = {r["Outlet Code"].strip(): r["Type"].strip() for r in outlets}
    outlet_val = defaultdict(float)
    outlet_months_billed = defaultdict(int)
    for r in billing:
        oc = r["Outlet Code"].strip()
        outlet_val[oc] += float(r["Value"])
        outlet_months_billed[oc] += 1
    visit_count_by_outlet = Counter(r["Outlet Code"].strip() for r in visits)

    # Ghost outlets: visited often, never billed
    ghosts = [(oc, visit_count_by_outlet[oc]) for oc in outlet_set if oc not in bill_outlets and visit_count_by_outlet[oc] > 0]
    ghosts.sort(key=lambda x: -x[1])
    print(f"\n[H1] Ghost outlets (in master, NEVER billed, visited >=1): {len(ghosts)} outlets")
    print(f"  visited >=5: {sum(1 for _, c in ghosts if c >= 5)}")
    print(f"  visited >=10: {sum(1 for _, c in ghosts if c >= 10)}")
    print(f"  visited >=15: {sum(1 for _, c in ghosts if c >= 15)}")
    print(f"  top 15 ghosts: {[(oc, c, outlet_town[oc], outlet_type[oc], outlet_by_code[oc]['Status']) for oc, c in ghosts[:15]]}")

    # Visit distribution across all outlets
    v_counts = [visit_count_by_outlet[oc] for oc in outlet_set]
    print(f"\nVisits per outlet: never_visited={sum(1 for c in v_counts if c==0)}, min={min(v_counts)}, median={median(v_counts)}, mean={mean(v_counts):.2f}, max={max(v_counts)}")
    over_v = sorted([(oc, visit_count_by_outlet[oc], outlet_val[oc], outlet_months_billed[oc]) for oc in outlet_set], key=lambda x: -x[1])
    print(f"Top 15 most-visited outlets (code, visits, total_val, mos_billed):")
    for oc, vc, val, mb in over_v[:15]:
        print(f"  {oc}: {vc} visits, Rs {val:,.0f}, {mb} mos, {outlet_town[oc]}, {outlet_type[oc]}, status={outlet_by_code[oc]['Status']!r}")

    # Neglected outlets: high value / billing but rarely visited
    billed_list = [(oc, outlet_val[oc], visit_count_by_outlet[oc], outlet_months_billed[oc]) for oc in bill_outlets if oc in outlet_set]
    billed_list.sort(key=lambda x: -x[1])
    top20pct_n = int(len(billed_list) * 0.2)
    top20pct_val_sum = sum(x[1] for x in billed_list[:top20pct_n])
    total_val = sum(x[1] for x in billed_list)
    print(f"\n[H2] Neglected high-value outlets:")
    print(f"  Billing outlets with 0 visits: {sum(1 for x in billed_list if x[2]==0)}")
    print(f"  Billing outlets with <=2 visits: {sum(1 for x in billed_list if x[2]<=2)}")
    print(f"  Billing outlets with <=3 visits: {sum(1 for x in billed_list if x[2]<=3)}")
    print(f"  Top 20% billed ({top20pct_n} outlets) with <=3 visits: {sum(1 for x in billed_list[:top20pct_n] if x[2]<=3)}")
    print(f"  Top 20% billed ({top20pct_n} outlets) with <=2 visits: {sum(1 for x in billed_list[:top20pct_n] if x[2]<=2)}")
    print(f"  Top 20% billed ({top20pct_n} outlets) with 0 visits: {sum(1 for x in billed_list[:top20pct_n] if x[2]==0)}")
    neg_top = [x for x in billed_list[:top20pct_n] if x[2] <= 5][:10]
    print("  Sample top-20%-value outlets with <=5 visits:", [(x[0], f"Rs {x[1]:,.0f}", f"{x[2]}v", f"{x[3]}m", outlet_town[x[0]], outlet_type[x[0]]) for x in neg_top])

    # [H3] Value concentration
    top10_n = int(len(billed_list) * 0.1)
    top10_all_n = int(len(outlet_set) * 0.1)
    top20_all_n = int(len(outlet_set) * 0.2)
    print(f"\n[H3] Value concentration (Total 6-mo value = Rs {total_val:,.0f}, {total_val/1e7:.2f} Cr):")
    print(f"  Top 10% of billing outlets ({top10_n}): Rs {sum(x[1] for x in billed_list[:top10_n])/1e7:.2f} Cr ({sum(x[1] for x in billed_list[:top10_n])/total_val*100:.1f}%)")
    print(f"  Top 20% of billing outlets ({top20pct_n}): Rs {top20pct_val_sum/1e7:.2f} Cr ({top20pct_val_sum/total_val*100:.1f}%)")
    print(f"  Top 10% of ALL master outlets ({top10_all_n}): {sum(x[1] for x in billed_list[:top10_all_n])/total_val*100:.1f}%")
    print(f"  Top 20% of ALL master outlets ({top20_all_n}): {sum(x[1] for x in billed_list[:top20_all_n])/total_val*100:.1f}%")
    print("  By Type:")
    by_type = defaultdict(lambda: [0, 0, 0.0, 0])
    for r in outlets:
        oc = r["Outlet Code"].strip()
        t = r["Type"].strip()
        by_type[t][0] += 1
        if oc in bill_outlets:
            by_type[t][1] += 1
        by_type[t][2] += outlet_val[oc]
        by_type[t][3] += visit_count_by_outlet[oc]
    for t, (n, nb, val, nv) in sorted(by_type.items(), key=lambda x: -x[1][2]):
        print(f"    {t}: {n} outlets ({nb} billed), Rs {val/1e7:.2f} Cr ({val/total_val*100:.1f}%), {nv} visits ({nv/len(visits)*100:.1f}%)")
    print("  By Town:")
    by_town = defaultdict(lambda: [0, 0, 0.0, 0])
    for r in outlets:
        oc = r["Outlet Code"].strip()
        t = normalize_town_draft(r["Town"])
        by_town[t][0] += 1
        if oc in bill_outlets:
            by_town[t][1] += 1
        by_town[t][2] += outlet_val[oc]
        by_town[t][3] += visit_count_by_outlet[oc]
    for t, (n, nb, val, nv) in sorted(by_town.items(), key=lambda x: -x[1][2]):
        print(f"    {t}: {n} outlets ({nb} billed), Rs {val/1e7:.2f} Cr ({val/total_val*100:.1f}%), {nv} visits ({nv/len(visits)*100:.1f}%)")

    # [H4] Shared-wall clusters within 50m (also check 100m, 200m)
    print(f"\n[H4] Shared-wall / proximity clusters:")
    for rad in (25, 50, 100):
        pairs = []
        involved = set()
        by_t = Counter()
        for i in range(len(valid_coords)):
            c1, t1, la1, lo1 = valid_coords[i]
            for j in range(i + 1, len(valid_coords)):
                c2, t2, la2, lo2 = valid_coords[j]
                d = haversine_m(la1, lo1, la2, lo2)
                if d <= rad:
                    pairs.append((c1, c2, t1, round(d, 1)))
                    involved.add(c1)
                    involved.add(c2)
                    by_t[t1] += 1
        print(f"  Within {rad}m: {len(pairs)} pairs, {len(involved)} unique outlets, pairs by town={dict(by_t.most_common())}")
        if rad == 50:
            # Connected components
            adj = defaultdict(set)
            for c1, c2, t1, d in pairs:
                adj[c1].add(c2)
                adj[c2].add(c1)
            seen = set()
            clusters = []
            for node in sorted(adj):
                if node in seen:
                    continue
                comp = []
                stack = [node]
                while stack:
                    u = stack.pop()
                    if u in seen:
                        continue
                    seen.add(u)
                    comp.append(u)
                    stack.extend(adj[u] - seen)
                clusters.append(sorted(comp))
            print(f"  Connected clusters (<=50m): {len(clusters)}")
            for comp in sorted(clusters, key=lambda x: (-len(x), x[0])):
                print(f"    size={len(comp)} town={outlet_town[comp[0]]}: {comp} -> {[outlet_by_code[c]['Outlet Name'] for c in comp]}")

    # [H5] BDM-level anomaly / fabrication analysis
    print(f"\n[H5] BDM-level quality & anomaly table (using DMY assumed dates for day-level stats):")
    bdm_terr = {r["BDM Code"].strip(): r["Territory"].strip() for r in bdms}
    by_bdm_rows = defaultdict(list)
    for r, dt, tag in vdate_parsed:
        by_bdm_rows[r["BDM Code"].strip()].append((r, dt, tag))

    header = f"{'BDM':6} {'Name':12} {'Terr':11} {'N':>4} {'Days':>4} {'V/Day':>5} {'MaxD':>4} {'BlankD':>6} {'IdentD%':>7} {'Round00%':>8} {'Round30%':>8} {'OffTerr':>7} {'Sun':>3} {'Ngt<8>=20':>9} {'Burst<=5m':>9} {'MultiTwnD':>9}"
    print(header)
    for bc in sorted(bdm_map):
        rows = by_bdm_rows[bc]
        n = len(rows)
        durs_b = [int(float(r["Duration (mins)"])) for r, _, _ in rows if r["Duration (mins)"].strip()]
        blank_d = n - len(durs_b)
        top_d_share = (Counter(durs_b).most_common(1)[0][1] / len(durs_b) * 100) if durs_b else 0
        cis = [r["Check In"].strip() for r, _, _ in rows if r["Check In"].strip()]
        mns = [int(c.split(":")[1]) for c in cis if ":" in c]
        hrs = [int(c.split(":")[0]) for c in cis if ":" in c]
        r00 = sum(1 for mn in mns if mn == 0) / len(mns) * 100 if mns else 0
        r30 = sum(1 for mn in mns if mn % 30 == 0) / len(mns) * 100 if mns else 0
        off_t = sum(1 for r, _, _ in rows if r["Outlet Code"].strip() in outlet_town and outlet_town[r["Outlet Code"].strip()] != bdm_terr[bc])
        suns = sum(1 for _, dt, _ in rows if dt and dt.weekday() == 6)
        night = sum(1 for h in hrs if h < 8 or h >= 20)
        by_day = defaultdict(list)
        for r, dt, _ in rows:
            if dt:
                by_day[dt.date()].append(r)
        days = len(by_day)
        vday = n / days if days else 0
        maxd = max(len(v) for v in by_day.values()) if by_day else 0
        multi_twn_days = sum(
            1 for d, vlist in by_day.items()
            if len({outlet_town[x["Outlet Code"].strip()] for x in vlist if x["Outlet Code"].strip() in outlet_town}) > 1
        )
        # Bursts <=5m apart on same day
        bursts = 0
        for d, vlist in by_day.items():
            mins = []
            for x in vlist:
                ci = x["Check In"].strip()
                if re.fullmatch(r"\d{1,2}:\d{2}", ci):
                    hh, mm = ci.split(":")
                    mins.append(int(hh) * 60 + int(mm))
            mins.sort()
            for a, b in zip(mins, mins[1:]):
                if b - a <= 5:
                    bursts += 1
        print(f"{bc:6} {bdm_map[bc]:12} {bdm_terr[bc]:11} {n:4d} {days:4d} {vday:5.1f} {maxd:4d} {blank_d:6d} {top_d_share:6.1f}% {r00:7.1f}% {r30:7.1f}% {off_t:7d} {suns:3d} {night:9d} {bursts:9d} {multi_twn_days:9d}")

    print("\nTop duration value per BDM:")
    for bc in sorted(bdm_map):
        durs_b = [int(float(r["Duration (mins)"])) for r, _, _ in by_bdm_rows[bc] if r["Duration (mins)"].strip()]
        print(f"  {bc} ({bdm_map[bc]}): {Counter(durs_b).most_common(5)}")

    # Same day check-in hour distribution & Sunday ISO-only per BDM
    print("\nISO-only unambiguous Sunday visits per BDM:")
    for bc in sorted(bdm_map):
        s_iso = sum(1 for r, dt, tag in by_bdm_rows[bc] if tag == "iso" and dt and dt.weekday() == 6)
        tot_iso = sum(1 for r, dt, tag in by_bdm_rows[bc] if tag == "iso")
        print(f"  {bc} ({bdm_map[bc]}): {s_iso} / {tot_iso} ISO visits on Sunday")

    # Outlet-to-BDM mapping check: territory vs historical visits
    print("\n" + "=" * 80)
    print("7. OUTLET -> BDM MAPPING COMPARISON (Territory vs Visit History)")
    print("=" * 80)
    terr_to_bdm = {r["Territory"].strip(): r["BDM Code"].strip() for r in bdms}
    outlet_terr_bdm = {}
    unmatched_terr = set()
    for r in outlets:
        oc = r["Outlet Code"].strip()
        t = normalize_town_draft(r["Town"])
        if t in terr_to_bdm:
            outlet_terr_bdm[oc] = terr_to_bdm[t]
        else:
            unmatched_terr.add(t)
    print(f"Towns not matching any BDM territory: {unmatched_terr}")
    outlet_visit_bdms = defaultdict(Counter)
    for r in visits:
        oc = r["Outlet Code"].strip()
        bc = r["BDM Code"].strip()
        if oc in outlet_set:
            outlet_visit_bdms[oc][bc] += 1
    agree = 0
    disagree = []
    no_visits = 0
    multi_bdm = 0
    for oc in sorted(outlet_set):
        tb = outlet_terr_bdm.get(oc)
        vc = outlet_visit_bdms.get(oc)
        if not vc:
            no_visits += 1
            continue
        if len(vc) > 1:
            multi_bdm += 1
        top_b = vc.most_common(1)[0][0]
        if top_b == tb:
            agree += 1
        else:
            disagree.append((oc, outlet_town[oc], tb, dict(vc)))
    print(f"Outlets with visits: {len(outlet_set)-no_visits}, no visits: {no_visits}")
    print(f"Outlets visited by >1 BDM: {multi_bdm}")
    print(f"Modal visiting BDM agrees with territory BDM: {agree}, disagrees: {len(disagree)}")
    if disagree:
        print("  Disagreements sample:", disagree[:15])

    # Check ISO-only visit months per BDM & check if some towns show up in off-territory visits
    print("\nOff-territory visits sample (first 15):")
    off_samples = [
        (r["Visit ID"], r["BDM Code"], bdm_terr[r["BDM Code"].strip()], r["Outlet Code"], outlet_town[r["Outlet Code"].strip()], r["Visit Date"])
        for r in visits
        if r["Outlet Code"].strip() in outlet_town and outlet_town[r["Outlet Code"].strip()] != bdm_terr[r["BDM Code"].strip()]
    ]
    for s in off_samples[:15]:
        print(" ", s)

    # Check BDM day-level working hours (earliest check-in, latest check-in, median)
    print("\nCheck-in hour & daily span summary (all visits):")
    by_bdm_day_hrs = defaultdict(list)
    for r, dt, _ in vdate_parsed:
        ci = r["Check In"].strip()
        if dt and re.fullmatch(r"\d{1,2}:\d{2}", ci):
            hh, mm = [int(x) for x in ci.split(":")]
            by_bdm_day_hrs[(r["BDM Code"].strip(), dt.date())].append(hh * 60 + mm)
    spans = [(max(v) - min(v)) / 60.0 for v in by_bdm_day_hrs.values() if len(v) >= 2]
    counts_pd = [len(v) for v in by_bdm_day_hrs.values()]
    print(f"  BDM-days: {len(by_bdm_day_hrs)}, visits/day min={min(counts_pd)}, median={median(counts_pd)}, mean={mean(counts_pd):.2f}, max={max(counts_pd)}")
    print(f"  Span (hrs, days with >=2 visits): median={median(spans):.2f}, mean={mean(spans):.2f}, max={max(spans):.2f}")
    print(f"  Multi-town BDM-days overall: {sum(1 for (bc, d) in by_bdm_day_hrs if len({outlet_town[x['Outlet Code'].strip()] for x, dt, _ in by_bdm_rows[bc] if dt and dt.date()==d and x['Outlet Code'].strip() in outlet_town}) > 1)}")


if __name__ == "__main__":
    main()
