"""Deterministic, re-runnable data cleaning pipeline: data/raw -> data/clean.

Rules:
- Never modifies data/raw/.
- Never silently drops or merges rows: raw values are kept beside cleaned ones
  and quality flags mark anomalies and ambiguities.
- Uses only Python stdlib so it runs cleanly on any machine.
"""
from __future__ import annotations

import csv
import json
import math
import re
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any

RAW_DIR = Path("data/raw")
CLEAN_DIR = Path("data/clean")

TOWN_MAP: dict[str, str] = {
    "chennai": "Chennai",
    "madras": "Chennai",
    "coimbatore": "Coimbatore",
    "cbe": "Coimbatore",
    "dindigul": "Dindigul",
    "erode": "Erode",
    "karur": "Karur",
    "madurai": "Madurai",
    "mdu": "Madurai",
    "salem": "Salem",
    "thanjavur": "Thanjavur",
    "tanjore": "Thanjavur",
    "tirunelveli": "Tirunelveli",
    "nellai": "Tirunelveli",
    "tirupur": "Tirupur",
    "tiruppur": "Tirupur",
    "trichy": "Trichy",
    "tiruchirappalli": "Trichy",
    "tiruchirapalli": "Trichy",
    "vellore": "Vellore",
}

PURPOSE_MAP: dict[str, str] = {
    "routine": "Routine Visit",
    "routine visit": "Routine Visit",
    "followup": "Follow-up",
    "follow up": "Follow-up",
    "follow-up": "Follow-up",
    "collection": "Collection",
    "complaint": "Complaint",
    "new onboarding": "New Onboarding",
    "order": "Order",
    "stock check": "Stock Check",
}

STATUS_MAP: dict[str, str] = {
    "active": "Active",
    "dormant": "Dormant",
    "hold": "Hold",
    "inactive": "Inactive",
}


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2.0 * r * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))


def normalize_ws(value: str) -> str:
    return re.sub(r"\s+", " ", value.strip())


def normalize_town(raw: str) -> tuple[str, bool]:
    """Return (canonical_town, was_changed)."""
    key = normalize_ws(raw).lower()
    if key in TOWN_MAP:
        canon = TOWN_MAP[key]
        return canon, (raw != canon)
    fallback = normalize_ws(raw).title()
    return fallback, True


def normalize_status(raw: str) -> tuple[str, str]:
    """Return (status_clean, status_flag)."""
    s = raw.strip()
    if not s:
        return "", "missing"
    canon = STATUS_MAP.get(s.lower())
    if canon is None:
        return s, "unknown"
    return canon, ("normalized_case" if s != canon else "clean")


def normalize_credit_days(raw: str) -> tuple[str, str]:
    """Return (credit_days_clean_str, credit_days_flag). COD maps to 0 days."""
    s = raw.strip()
    if not s:
        return "", "missing"
    low = s.lower()
    if low == "cod":
        return "0", "cod_mapped_to_0"
    m = re.fullmatch(r"(\d+)\s*(?:days?)?", low)
    if m:
        val = str(int(m.group(1)))
        flag = "stripped_text" if s != val else "clean"
        return val, flag
    return "", f"unparsed:{s}"


def normalize_phone(raw: str) -> tuple[str, str]:
    """Return (10_digit_phone_or_empty, phone_flag)."""
    s = raw.strip()
    if not s:
        return "", "missing"
    digits = re.sub(r"\D", "", s)
    if digits == "0" or set(digits) == {"0"}:
        return "", "placeholder_zero"
    if len(digits) == 12 and digits.startswith("91"):
        return digits[2:], "stripped_country_code"
    if len(digits) == 11 and digits.startswith("0"):
        return digits[1:], "stripped_leading_zero"
    if len(digits) == 10:
        return digits, ("clean" if s == digits else "stripped_punctuation")
    return "", f"invalid_length:{len(digits)}"


def normalize_purpose(raw: str) -> tuple[str, str]:
    """Return (purpose_clean, purpose_flag)."""
    s = raw.strip()
    if not s:
        return "", "missing"
    canon = PURPOSE_MAP.get(normalize_ws(s).lower())
    if canon is None:
        return normalize_ws(s), "unknown"
    return canon, ("normalized" if s != canon else "clean")


def parse_date_dmy(raw: str) -> tuple[str, str, bool]:
    """Parse date using evidence-backed DD/MM/YYYY rule for slash dates.

    Returns (iso_date_or_empty, format_tag, is_ambiguous_dmy_vs_mdy).
    """
    s = raw.strip()
    if not s:
        return "", "missing", False
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
        dt = datetime.strptime(s, "%Y-%m-%d")
        return dt.strftime("%Y-%m-%d"), "iso", False
    m_slash = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", s)
    if m_slash:
        a, b = int(m_slash.group(1)), int(m_slash.group(2))
        if a <= 31 and b <= 12:
            dt = datetime.strptime(s, "%d/%m/%Y")
            ambig = a <= 12 and b <= 12 and a != b
            return dt.strftime("%Y-%m-%d"), "dmy_slash", ambig
        if a <= 12 and b <= 31:
            # Explicit fallback only if DD/MM impossible (none expected in this data)
            dt = datetime.strptime(s, "%m/%d/%Y")
            return dt.strftime("%Y-%m-%d"), "mdy_slash_fallback", True
        return "", "unparsed", True
    for fmt, tag in [("%d-%b-%y", "d_mon_yy"), ("%d-%b-%Y", "d_mon_yyyy")]:
        try:
            dt = datetime.strptime(s, fmt)
            return dt.strftime("%Y-%m-%d"), tag, False
        except ValueError:
            pass
    return "", "unparsed", True


def check_slash_evidence(values: list[str]) -> dict[str, int]:
    first_gt_12 = second_gt_12 = both_le_12 = both_le_12_distinct = invalid = 0
    for v in values:
        m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", v.strip())
        if not m:
            continue
        a, b = int(m.group(1)), int(m.group(2))
        if a > 12 and b > 12:
            invalid += 1
        elif a > 12:
            first_gt_12 += 1
        elif b > 12:
            second_gt_12 += 1
        else:
            both_le_12 += 1
            if a != b:
                both_le_12_distinct += 1
    return {
        "first_gt_12_dmy": first_gt_12,
        "second_gt_12_mdy": second_gt_12,
        "both_le_12_total": both_le_12,
        "both_le_12_distinct_ambiguous": both_le_12_distinct,
        "both_gt_12_invalid": invalid,
    }


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def write_csv(path: Path, rows: list[dict[str, Any]], fieldnames: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        for r in rows:
            w.writerow(r)


def run_pipeline(raw_dir: Path = RAW_DIR, clean_dir: Path = CLEAN_DIR) -> dict[str, Any]:
    bdms_raw = read_csv(raw_dir / "bdms.csv")
    outlets_raw = read_csv(raw_dir / "outlets.csv")
    billing_raw = read_csv(raw_dir / "billing-monthly.csv")
    visits_raw = read_csv(raw_dir / "visit-log.csv")

    clean_dir.mkdir(parents=True, exist_ok=True)

    # --- 1. BDMs ---
    bdms_clean: list[dict[str, Any]] = []
    terr_to_bdm: dict[str, str] = {}
    bdm_terr: dict[str, str] = {}
    bdm_name_map: dict[str, str] = {}
    for r in bdms_raw:
        bc = r["BDM Code"].strip()
        name = normalize_ws(r["Name"])
        terr, _ = normalize_town(r["Territory"])
        phone_c, phone_f = normalize_phone(r["Phone"])
        joined_c, joined_fmt, joined_amb = parse_date_dmy(r["Joined"])
        terr_to_bdm[terr] = bc
        bdm_terr[bc] = terr
        bdm_name_map[bc] = name
        bdms_clean.append({
            "bdm_code": bc,
            "bdm_name": name,
            "territory": terr,
            "phone_raw": r["Phone"],
            "phone_clean": phone_c,
            "phone_flag": phone_f,
            "joined_raw": r["Joined"],
            "joined_clean": joined_c,
            "joined_fmt": joined_fmt,
            "joined_ambiguous": int(joined_amb),
        })

    # --- 2. Billing (needed for summary flags on shared-wall pairs) ---
    outlet_set = {r["Outlet Code"].strip() for r in outlets_raw}
    billing_clean: list[dict[str, Any]] = []
    outlet_total_val: dict[str, float] = defaultdict(float)
    outlet_pos_months: dict[str, set[str]] = defaultdict(set)
    for r in billing_raw:
        oc = r["Outlet Code"].strip()
        mo = r["Month"].strip()
        units = int(float(r["Units"].strip()))
        value = float(r["Value"].strip())
        is_zero = units == 0 and value == 0
        avg_price = round(value / units, 2) if units > 0 else ""
        price_outlier = (units > 0 and (value / units < 30000 or value / units > 200000))
        orphan = oc not in outlet_set
        outlet_total_val[oc] += value
        if units > 0:
            outlet_pos_months[oc].add(mo)
        billing_clean.append({
            "outlet_code": oc,
            "month": mo,
            "units": units,
            "value": int(round(value)),
            "avg_unit_price": avg_price,
            "is_zero_billing": int(is_zero),
            "is_non_positive": int(units < 0 or value < 0),
            "price_outlier_flag": int(price_outlier),
            "is_orphan_outlet": int(orphan),
        })

    # --- 3. Outlets + Haversine proximity (<=50m) ---
    # First parse coords and names
    parsed_outlets: list[dict[str, Any]] = []
    coords_valid: list[tuple[str, float, float]] = []
    onb_evidence = check_slash_evidence([r["Onboarded"] for r in outlets_raw])
    for r in outlets_raw:
        oc = r["Outlet Code"].strip()
        name_raw = r["Outlet Name"]
        name_clean = normalize_ws(name_raw)
        name_missing = not name_clean
        otype = normalize_ws(r["Type"])
        town_clean, town_changed = normalize_town(r["Town"])
        owner_raw = r["Owner Name"]
        owner_clean = normalize_ws(owner_raw)
        phone_c, phone_f = normalize_phone(r["Phone"])
        onb_c, onb_fmt, onb_amb = parse_date_dmy(r["Onboarded"])
        cred_c, cred_f = normalize_credit_days(r["Credit Days"])
        status_c, status_f = normalize_status(r["Status"])
        lat_raw, lng_raw = r["Latitude"].strip(), r["Longitude"].strip()
        lat_c: str | float = ""
        lng_c: str | float = ""
        coords_flag = "missing"
        if lat_raw and lng_raw:
            try:
                laf, lof = float(lat_raw), float(lng_raw)
                if 7.5 <= laf <= 14.0 and 76.0 <= lof <= 81.0:
                    lat_c, lng_c = round(laf, 6), round(lof, 6)
                    coords_flag = "valid"
                    coords_valid.append((oc, laf, lof))
                else:
                    coords_flag = "outside_tn_box"
            except ValueError:
                coords_flag = "unparsed"
        parsed_outlets.append({
            "outlet_code": oc,
            "outlet_name_raw": name_raw,
            "outlet_name_clean": name_clean,
            "outlet_name_missing": int(name_missing),
            "type": otype,
            "town_raw": r["Town"],
            "town_clean": town_clean,
            "town_normalized_flag": int(town_changed),
            "owner_name_raw": owner_raw,
            "owner_name_clean": owner_clean,
            "phone_raw": r["Phone"],
            "phone_clean": phone_c,
            "phone_flag": phone_f,
            "onboarded_raw": r["Onboarded"],
            "onboarded_clean": onb_c,
            "onboarded_fmt": onb_fmt,
            "onboarded_ambiguous": int(onb_amb),
            "credit_days_raw": r["Credit Days"],
            "credit_days_clean": cred_c,
            "credit_days_flag": cred_f,
            "latitude": lat_c,
            "longitude": lng_c,
            "coords_flag": coords_flag,
            "status_raw": r["Status"],
            "status_clean": status_c,
            "status_flag": status_f,
        })

    outlet_idx = {o["outlet_code"]: o for o in parsed_outlets}

    # Compute nearest neighbour & all <=50m pairs
    nearest: dict[str, tuple[str, float]] = {}
    neighbours_50m: dict[str, list[str]] = defaultdict(list)
    shared_wall_pairs: list[dict[str, Any]] = []
    for i in range(len(coords_valid)):
        c1, la1, lo1 = coords_valid[i]
        for j in range(i + 1, len(coords_valid)):
            c2, la2, lo2 = coords_valid[j]
            d = haversine_m(la1, lo1, la2, lo2)
            if c1 not in nearest or d < nearest[c1][1]:
                nearest[c1] = (c2, d)
            if c2 not in nearest or d < nearest[c2][1]:
                nearest[c2] = (c1, d)
            if d <= 50.0:
                neighbours_50m[c1].append(c2)
                neighbours_50m[c2].append(c1)
                o1, o2 = outlet_idx[c1], outlet_idx[c2]
                same_owner = o1["owner_name_clean"].lower() == o2["owner_name_clean"].lower()
                same_phone = bool(o1["phone_clean"] and o1["phone_clean"] == o2["phone_clean"])
                same_base_name = (
                    re.sub(r"\s*-\s*branch$", "", o1["outlet_name_clean"].lower()).strip()
                    == re.sub(r"\s*-\s*branch$", "", o2["outlet_name_clean"].lower()).strip()
                )
                shared_wall_pairs.append({
                    "outlet_a": c1,
                    "outlet_a_name": o1["outlet_name_clean"],
                    "outlet_a_value": int(round(outlet_total_val[c1])),
                    "outlet_b": c2,
                    "outlet_b_name": o2["outlet_name_clean"],
                    "outlet_b_value": int(round(outlet_total_val[c2])),
                    "town": o1["town_clean"],
                    "distance_m": round(d, 1),
                    "same_owner": int(same_owner),
                    "same_phone": int(same_phone),
                    "same_base_name": int(same_base_name),
                    "pair_type": "exact_0m_possible_duplicate_or_branch" if d == 0.0 and same_owner else "nearby_distinct_shop",
                })

    # --- 4. Visits (parse dates, flags, and compute mapping comparison) ---
    visit_date_evidence = check_slash_evidence([r["Visit Date"] for r in visits_raw])
    visits_parsed: list[dict[str, Any]] = []
    off_terr_pair_counts: Counter[tuple[str, str]] = Counter()
    outlet_visit_bdms: dict[str, Counter[str]] = defaultdict(Counter)
    outlet_visit_bdms_noburst: dict[str, Counter[str]] = defaultdict(Counter)

    for r in visits_raw:
        vid = r["Visit ID"].strip()
        bc = r["BDM Code"].strip()
        oc = r["Outlet Code"].strip()
        vdate_c, vdate_fmt, vdate_amb = parse_date_dmy(r["Visit Date"])
        ci_raw = r["Check In"].strip()
        ci_missing = not ci_raw
        ci_hr = ""
        ci_mn = ""
        ci_round_00 = 0
        ci_round_30 = 0
        ci_night = 0
        if not ci_missing and re.fullmatch(r"\d{1,2}:\d{2}", ci_raw):
            hh, mm = int(ci_raw.split(":")[0]), int(ci_raw.split(":")[1])
            ci_hr = f"{hh:02d}:{mm:02d}"
            ci_mn = hh * 60 + mm
            ci_round_00 = int(mm == 0)
            ci_round_30 = int(mm % 30 == 0)
            ci_night = int(hh < 8 or hh >= 20)
        dur_raw = r["Duration (mins)"].strip()
        dur_c = ""
        dur_missing = 1
        if dur_raw:
            try:
                dur_c = int(float(dur_raw))
                dur_missing = 0
            except ValueError:
                dur_missing = 1
        purp_c, purp_f = normalize_purpose(r["Purpose"])
        rem_raw = r["Remarks"]
        rem_clean = normalize_ws(rem_raw).lower()
        is_closed_unavail = int(
            "shop closed" in rem_clean or "owner not available" in rem_clean
        )
        closed_long_dur = int(is_closed_unavail and dur_c != "" and int(dur_c) >= 20)
        is_sunday = int(datetime.strptime(vdate_c, "%Y-%m-%d").weekday() == 6) if vdate_c else 0
        o_town = outlet_idx[oc]["town_clean"] if oc in outlet_idx else ""
        b_terr = bdm_terr.get(bc, "")
        is_off_terr = int(bool(o_town and b_terr and o_town != b_terr))
        if is_off_terr:
            off_terr_pair_counts[(bc, oc)] += 1
        outlet_visit_bdms[oc][bc] += 1

        oname_raw = r["Outlet Name"]
        oname_clean = normalize_ws(oname_raw)
        oname_missing = int(not oname_clean)
        oname_backfilled = outlet_idx[oc]["outlet_name_clean"] if (oname_missing and oc in outlet_idx) else oname_clean

        visits_parsed.append({
            "visit_id": vid,
            "bdm_code": bc,
            "bdm_name_raw": r["BDM Name"],
            "bdm_name_clean": bdm_name_map.get(bc, normalize_ws(r["BDM Name"])),
            "outlet_code": oc,
            "outlet_name_raw": oname_raw,
            "outlet_name_clean": oname_backfilled,
            "outlet_name_missing_raw": oname_missing,
            "outlet_town_clean": o_town,
            "bdm_territory": b_terr,
            "visit_date_raw": r["Visit Date"],
            "visit_date_clean": vdate_c,
            "visit_date_fmt": vdate_fmt,
            "visit_date_ambiguous": int(vdate_amb),
            "visit_month": vdate_c[:7] if vdate_c else "",
            "is_sunday": is_sunday,
            "check_in_raw": r["Check In"],
            "check_in_clean": ci_hr,
            "check_in_missing": int(ci_missing),
            "check_in_hour": int(ci_hr.split(":")[0]) if ci_hr else "",
            "check_in_is_round_00": ci_round_00,
            "check_in_is_round_30": ci_round_30,
            "check_in_is_night": ci_night,
            "_check_in_mins": ci_mn,
            "duration_raw": r["Duration (mins)"],
            "duration_mins_clean": dur_c,
            "duration_missing": dur_missing,
            "purpose_raw": r["Purpose"],
            "purpose_clean": purp_c,
            "purpose_flag": purp_f,
            "remarks_raw": rem_raw,
            "remarks_clean": rem_clean,
            "remarks_missing": int(not rem_clean),
            "is_closed_or_unavailable": is_closed_unavail,
            "closed_with_long_duration": closed_long_dur,
            "is_off_territory": is_off_terr,
            "is_off_territory_burst": 0,  # filled next
            "is_dup_bdm_outlet_date": 0,
            "dup_group_size": 1,
            "is_burst_5min": 0,
            "is_orphan_outlet": int(oc not in outlet_idx),
            "is_orphan_bdm": int(bc not in bdm_name_map),
        })

    # Off-territory bursts (>=2 off-territory visits by same BDM to same outlet)
    for v in visits_parsed:
        if v["is_off_territory"] and off_terr_pair_counts[(v["bdm_code"], v["outlet_code"])] >= 2:
            v["is_off_territory_burst"] = 1
        else:
            outlet_visit_bdms_noburst[v["outlet_code"]][v["bdm_code"]] += 1

    # Duplicate (BDM, Outlet, parsed Visit Date) groups
    dup_groups: dict[tuple[str, str, str], list[dict[str, Any]]] = defaultdict(list)
    for v in visits_parsed:
        if v["visit_date_clean"]:
            dup_groups[(v["bdm_code"], v["outlet_code"], v["visit_date_clean"])].append(v)
    for key, grp in dup_groups.items():
        if len(grp) > 1:
            for v in grp:
                v["is_dup_bdm_outlet_date"] = 1
                v["dup_group_size"] = len(grp)

    # Burst <=5 min check (same BDM, same parsed date)
    by_bdm_day: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for v in visits_parsed:
        if v["visit_date_clean"] and v["_check_in_mins"] != "":
            by_bdm_day[(v["bdm_code"], v["visit_date_clean"])].append(v)
    for grp in by_bdm_day.values():
        grp_sorted = sorted(grp, key=lambda x: (int(x["_check_in_mins"]), x["visit_id"]))
        for a, b in zip(grp_sorted, grp_sorted[1:]):
            if int(b["_check_in_mins"]) - int(a["_check_in_mins"]) <= 5:
                a["is_burst_5min"] = 1
                b["is_burst_5min"] = 1

    # Drop helper private key
    for v in visits_parsed:
        v.pop("_check_in_mins", None)

    # --- 5. Outlet-to-BDM mapping comparison + enrich outlets ---
    mapping_rows: list[dict[str, Any]] = []
    outlets_clean: list[dict[str, Any]] = []
    for o in parsed_outlets:
        oc = o["outlet_code"]
        bdm_terr_code = terr_to_bdm.get(o["town_clean"], "")
        v_cnts = outlet_visit_bdms.get(oc, Counter())
        v_cnts_nb = outlet_visit_bdms_noburst.get(oc, Counter())
        modal_bdm = sorted(v_cnts.items(), key=lambda x: (-x[1], x[0]))[0][0] if v_cnts else ""
        modal_nb = sorted(v_cnts_nb.items(), key=lambda x: (-x[1], x[0]))[0][0] if v_cnts_nb else ""
        conflict = int(bool(modal_bdm and bdm_terr_code and modal_bdm != bdm_terr_code))
        conflict_nb = int(bool(modal_nb and bdm_terr_code and modal_nb != bdm_terr_code))
        nn_code, nn_dist = nearest.get(oc, ("", -1.0))
        n50 = neighbours_50m.get(oc, [])
        exact_0m = any(
            (p["outlet_a"] == oc or p["outlet_b"] == oc) and p["distance_m"] == 0.0
            for p in shared_wall_pairs
        )
        same_owner_0m = any(
            (p["outlet_a"] == oc or p["outlet_b"] == oc) and p["distance_m"] == 0.0 and p["same_owner"] == 1
            for p in shared_wall_pairs
        )
        if conflict:
            note = f"Territory says {bdm_terr_code}, modal visit says {modal_bdm} ({dict(sorted(v_cnts.items()))})"
        elif not v_cnts:
            note = "No visits logged; assigned by territory"
        elif len(v_cnts) > 1:
            note = f"Minor off-territory visit(s): {dict(sorted(v_cnts.items()))}"
        else:
            note = "Territory and visit history agree"

        mapping_rows.append({
            "outlet_code": oc,
            "town_clean": o["town_clean"],
            "bdm_by_territory": bdm_terr_code,
            "bdm_by_modal_visit": modal_bdm,
            "bdm_by_modal_visit_excl_burst": modal_nb,
            "total_visits": sum(v_cnts.values()),
            "distinct_bdms_visiting": len(v_cnts),
            "conflict_terr_vs_modal": conflict,
            "conflict_terr_vs_modal_excl_burst": conflict_nb,
            "chosen_bdm_code": bdm_terr_code,
            "note": note,
        })

        o_enriched = dict(o)
        o_enriched.update({
            "assigned_bdm_code": bdm_terr_code,
            "bdm_by_modal_visit": modal_bdm,
            "bdm_mapping_conflict": conflict,
            "nearest_neighbour_code": nn_code,
            "nearest_neighbour_m": round(nn_dist, 1) if nn_dist >= 0 else "",
            "neighbours_within_50m": len(n50),
            "neighbour_codes_50m": ";".join(sorted(n50)),
            "is_shared_wall_50m": int(len(n50) > 0),
            "is_exact_0m_pair": int(exact_0m),
            "is_same_owner_0m_pair": int(same_owner_0m),
        })
        outlets_clean.append(o_enriched)

    # --- 6. Write cleaned CSVs ---
    write_csv(clean_dir / "bdms_clean.csv", bdms_clean, list(bdms_clean[0].keys()))
    write_csv(clean_dir / "outlets_clean.csv", outlets_clean, list(outlets_clean[0].keys()))
    write_csv(clean_dir / "billing_clean.csv", billing_clean, list(billing_clean[0].keys()))
    write_csv(clean_dir / "visits_clean.csv", visits_parsed, list(visits_parsed[0].keys()))
    write_csv(clean_dir / "outlet_bdm_mapping_compare.csv", mapping_rows, list(mapping_rows[0].keys()))
    write_csv(
        clean_dir / "shared_wall_pairs.csv",
        sorted(shared_wall_pairs, key=lambda x: (x["town"], x["distance_m"], x["outlet_a"])),
        list(shared_wall_pairs[0].keys()),
    )

    # --- 7. Summary JSON for exact reporting ---
    summary: dict[str, Any] = {
        "row_counts": {
            "bdms_raw": len(bdms_raw), "bdms_clean": len(bdms_clean),
            "outlets_raw": len(outlets_raw), "outlets_clean": len(outlets_clean),
            "billing_raw": len(billing_raw), "billing_clean": len(billing_clean),
            "visits_raw": len(visits_raw), "visits_clean": len(visits_parsed),
        },
        "bdms": {
            "phone_flags": dict(Counter(r["phone_flag"] for r in bdms_clean)),
        },
        "outlets": {
            "town_raw_unique": len({r["town_raw"] for r in outlets_clean}),
            "town_clean_unique": len({r["town_clean"] for r in outlets_clean}),
            "town_changed_rows": sum(r["town_normalized_flag"] for r in outlets_clean),
            "town_counts_clean": dict(Counter(r["town_clean"] for r in outlets_clean).most_common()),
            "type_counts": dict(Counter(r["type"] for r in outlets_clean).most_common()),
            "status_flags": dict(Counter(r["status_flag"] for r in outlets_clean)),
            "status_counts_clean": dict(Counter(r["status_clean"] or "(blank)" for r in outlets_clean).most_common()),
            "credit_days_flags": dict(Counter(r["credit_days_flag"] for r in outlets_clean)),
            "credit_days_counts_clean": dict(Counter(r["credit_days_clean"] or "(blank)" for r in outlets_clean).most_common()),
            "onboarded_fmt": dict(Counter(r["onboarded_fmt"] for r in outlets_clean)),
            "onboarded_slash_evidence": onb_evidence,
            "onboarded_ambiguous_rows": sum(r["onboarded_ambiguous"] for r in outlets_clean),
            "onboarded_min": min(r["onboarded_clean"] for r in outlets_clean if r["onboarded_clean"]),
            "onboarded_max": max(r["onboarded_clean"] for r in outlets_clean if r["onboarded_clean"]),
            "phone_flags": dict(Counter(r["phone_flag"] for r in outlets_clean)),
            "outlet_name_missing": sum(r["outlet_name_missing"] for r in outlets_clean),
            "coords_flags": dict(Counter(r["coords_flag"] for r in outlets_clean)),
            "shared_wall_50m_pairs": len(shared_wall_pairs),
            "shared_wall_50m_outlets": sum(r["is_shared_wall_50m"] for r in outlets_clean),
            "exact_0m_same_owner_pairs": sum(1 for p in shared_wall_pairs if p["distance_m"] == 0.0 and p["same_owner"] == 1),
            "distinct_nearby_50m_pairs": sum(1 for p in shared_wall_pairs if not (p["distance_m"] == 0.0 and p["same_owner"] == 1)),
            "mapping_conflicts_terr_vs_modal": sum(r["conflict_terr_vs_modal"] for r in mapping_rows),
            "mapping_conflicts_terr_vs_modal_excl_burst": sum(r["conflict_terr_vs_modal_excl_burst"] for r in mapping_rows),
            "unvisited_outlets": sum(1 for r in mapping_rows if r["total_visits"] == 0),
            "multi_bdm_outlets": sum(1 for r in mapping_rows if r["distinct_bdms_visiting"] > 1),
        },
        "billing": {
            "rows": len(billing_clean),
            "distinct_outlets_any_row": len({r["outlet_code"] for r in billing_clean}),
            "distinct_outlets_pos": len({r["outlet_code"] for r in billing_clean if r["units"] > 0}),
            "zero_billing_rows": sum(r["is_zero_billing"] for r in billing_clean),
            "non_positive_rows": sum(r["is_non_positive"] for r in billing_clean),
            "orphan_rows": sum(r["is_orphan_outlet"] for r in billing_clean),
            "price_outlier_rows": sum(r["price_outlier_flag"] for r in billing_clean),
            "monthly_summary": {
                m: {
                    "rows": sum(1 for r in billing_clean if r["month"] == m),
                    "pos_outlets": sum(1 for r in billing_clean if r["month"] == m and r["units"] > 0),
                    "units": sum(r["units"] for r in billing_clean if r["month"] == m),
                    "value": sum(r["value"] for r in billing_clean if r["month"] == m),
                }
                for m in sorted({r["month"] for r in billing_clean})
            },
        },
        "visits": {
            "rows": len(visits_parsed),
            "visit_date_fmt": dict(Counter(r["visit_date_fmt"] for r in visits_parsed)),
            "visit_date_slash_evidence": visit_date_evidence,
            "visit_date_ambiguous_rows": sum(r["visit_date_ambiguous"] for r in visits_parsed),
            "visit_months": dict(sorted(Counter(r["visit_month"] for r in visits_parsed).items())),
            "visit_date_min": min(r["visit_date_clean"] for r in visits_parsed if r["visit_date_clean"]),
            "visit_date_max": max(r["visit_date_clean"] for r in visits_parsed if r["visit_date_clean"]),
            "outlet_name_missing_raw": sum(r["outlet_name_missing_raw"] for r in visits_parsed),
            "check_in_missing": sum(r["check_in_missing"] for r in visits_parsed),
            "check_in_round_00": sum(r["check_in_is_round_00"] for r in visits_parsed),
            "check_in_round_30": sum(r["check_in_is_round_30"] for r in visits_parsed),
            "check_in_night": sum(r["check_in_is_night"] for r in visits_parsed),
            "sundays": sum(r["is_sunday"] for r in visits_parsed),
            "sundays_iso_only": sum(r["is_sunday"] for r in visits_parsed if r["visit_date_fmt"] == "iso"),
            "duration_missing": sum(r["duration_missing"] for r in visits_parsed),
            "purpose_flags": dict(Counter(r["purpose_flag"] for r in visits_parsed)),
            "purpose_counts_clean": dict(Counter(r["purpose_clean"] or "(blank)" for r in visits_parsed).most_common()),
            "remarks_missing": sum(r["remarks_missing"] for r in visits_parsed),
            "closed_or_unavailable": sum(r["is_closed_or_unavailable"] for r in visits_parsed),
            "closed_with_long_duration_ge20": sum(r["closed_with_long_duration"] for r in visits_parsed),
            "dup_bdm_outlet_date_rows": sum(r["is_dup_bdm_outlet_date"] for r in visits_parsed),
            "dup_bdm_outlet_date_groups": sum(1 for grp in dup_groups.values() if len(grp) > 1),
            "dup_bdm_outlet_date_extra_rows": sum(len(grp) - 1 for grp in dup_groups.values() if len(grp) > 1),
            "burst_5min_rows": sum(r["is_burst_5min"] for r in visits_parsed),
            "off_territory_rows": sum(r["is_off_territory"] for r in visits_parsed),
            "off_territory_burst_rows": sum(r["is_off_territory_burst"] for r in visits_parsed),
            "off_territory_single_rows": sum(
                1 for r in visits_parsed if r["is_off_territory"] and not r["is_off_territory_burst"]
            ),
            "orphan_outlets": sum(r["is_orphan_outlet"] for r in visits_parsed),
            "orphan_bdms": sum(r["is_orphan_bdm"] for r in visits_parsed),
        },
    }
    (clean_dir / "cleaning_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


if __name__ == "__main__":
    res = run_pipeline()
    print(json.dumps(res, indent=2))
