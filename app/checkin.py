"""Server-side honest GPS check-in & ambiguity evaluation.

Never fakes a pass. Constants live in app/config.py:
- GPS_VERIFIED_RADIUS_M = 150.0
- GPS_MAX_RADIUS_M = 250.0
- GPS_MAX_ACCURACY_M = 100.0
- NEIGHBOUR_RADIUS_M = 50.0

Confirmation for location_ambiguous outlets MUST use Outlet Name or Code
(2-button tap saved as "BDM-declared"), NEVER owner name.
"""
from __future__ import annotations

import math
from typing import Any

from app.config import GPS_MAX_ACCURACY_M, GPS_MAX_RADIUS_M, GPS_VERIFIED_RADIUS_M


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2.0 * r * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))


def is_outlet_inherently_ambiguous(outlet: dict[str, Any]) -> bool:
    """True for all 22 flagged pairs / 44 outlets:
    - 20 exact 0.0m same-owner coordinate pairs (40 outlets)
    - 1 distinct nearby <=50m Erode pair OA0280/OA0620 (2 outlets)
    - 1 no-coord name+phone pair OA0329/OA0801 (2 outlets)
    """
    return bool(
        int(outlet.get("neighbours_within_50m") or 0) > 0
        or (outlet.get("duplicate_pair_rule") or "").strip() != ""
        or (outlet.get("paired_outlet_code") or "").strip() != ""
    )


def evaluate_checkin(
    outlet: dict[str, Any],
    neighbours: list[dict[str, Any]],
    user_lat: float | None,
    user_lng: float | None,
    gps_accuracy_m: float | None,
    gps_error: str | None = None,
    confirmed_outlet_ref: str | None = None,
) -> dict[str, Any]:
    """Compute honest check-in status server-side."""
    o_lat = outlet.get("latitude")
    o_lng = outlet.get("longitude")
    has_outlet_coords = o_lat is not None and o_lng is not None
    has_user_gps = user_lat is not None and user_lng is not None

    distance_m: float | None = None
    if has_outlet_coords and has_user_gps:
        distance_m = round(haversine_m(float(user_lat), float(user_lng), float(o_lat), float(o_lng)), 1)

    inherently_ambiguous = is_outlet_inherently_ambiguous(outlet)
    close_to_neighbour = False
    if has_user_gps and distance_m is not None and distance_m <= GPS_VERIFIED_RADIUS_M:
        for nb in neighbours:
            if nb.get("latitude") is not None and nb.get("longitude") is not None:
                nd = haversine_m(float(user_lat), float(user_lng), float(nb["latitude"]), float(nb["longitude"]))
                if nd <= GPS_VERIFIED_RADIUS_M:
                    close_to_neighbour = True
                    break

    ref_clean = (confirmed_outlet_ref or "").strip()
    confirmation_source = "BDM-declared" if ref_clean else ""

    # 1. Ambiguous pairs/duplicates/neighbours ALWAYS return location_ambiguous
    if inherently_ambiguous or close_to_neighbour:
        if outlet.get("duplicate_pair_rule") == "name_phone_match_no_coords":
            reason = "Possible duplicate listing (same name & phone, no GPS on file) — confirm outlet."
        elif inherently_ambiguous:
            reason = "Shares pin or sits within 50 m of another listing — GPS cannot distinguish."
        else:
            reason = f"GPS reading is within {int(GPS_VERIFIED_RADIUS_M)} m of multiple outlets."
        return {
            "checkin_status": "location_ambiguous",
            "checkin_reason": reason,
            "distance_m": distance_m,
            "gps_accuracy_m": round(float(gps_accuracy_m), 1) if gps_accuracy_m is not None else None,
            "confirmation_source": confirmation_source,
            "requires_declaration": True,
        }

    # 2. Missing outlet coords -> unverifiable
    if not has_outlet_coords:
        return {
            "checkin_status": "unverifiable",
            "checkin_reason": "No GPS coordinates on file for this outlet.",
            "distance_m": None,
            "gps_accuracy_m": round(float(gps_accuracy_m), 1) if gps_accuracy_m is not None else None,
            "confirmation_source": confirmation_source,
            "requires_declaration": False,
        }

    # 3. GPS denied / unavailable / timed out -> unverifiable
    if not has_user_gps:
        return {
            "checkin_status": "unverifiable",
            "checkin_reason": gps_error or "GPS unavailable or permission denied.",
            "distance_m": None,
            "gps_accuracy_m": None,
            "confirmation_source": confirmation_source,
            "requires_declaration": False,
        }

    # 4. Accuracy worse than GPS_MAX_ACCURACY_M (100 m) -> unverifiable
    if gps_accuracy_m is not None and float(gps_accuracy_m) > GPS_MAX_ACCURACY_M:
        return {
            "checkin_status": "unverifiable",
            "checkin_reason": (
                f"GPS accuracy (±{round(float(gps_accuracy_m))} m) exceeds "
                f"{int(GPS_MAX_ACCURACY_M)} m limit."
            ),
            "distance_m": distance_m,
            "gps_accuracy_m": round(float(gps_accuracy_m), 1),
            "confirmation_source": confirmation_source,
            "requires_declaration": False,
        }

    # 5. Distance checks
    if distance_m is not None and distance_m <= GPS_VERIFIED_RADIUS_M:
        acc_txt = f" (±{round(float(gps_accuracy_m))} m)" if gps_accuracy_m is not None else ""
        return {
            "checkin_status": "verified",
            "checkin_reason": f"Within {int(GPS_VERIFIED_RADIUS_M)} m of outlet pin ({round(distance_m)} m{acc_txt}).",
            "distance_m": distance_m,
            "gps_accuracy_m": round(float(gps_accuracy_m), 1) if gps_accuracy_m is not None else None,
            "confirmation_source": confirmation_source,
            "requires_declaration": False,
        }

    if distance_m is not None and distance_m <= GPS_MAX_RADIUS_M:
        return {
            "checkin_status": "unverifiable",
            "checkin_reason": (
                f"Outside verified radius ({round(distance_m)} m; "
                f"verified <= {int(GPS_VERIFIED_RADIUS_M)} m, max {int(GPS_MAX_RADIUS_M)} m)."
            ),
            "distance_m": distance_m,
            "gps_accuracy_m": round(float(gps_accuracy_m), 1) if gps_accuracy_m is not None else None,
            "confirmation_source": confirmation_source,
            "requires_declaration": False,
        }

    return {
        "checkin_status": "unverifiable",
        "checkin_reason": (
            f"Too far from outlet pin ({round(distance_m) if distance_m is not None else '?'} m; "
            f"max {int(GPS_MAX_RADIUS_M)} m)."
        ),
        "distance_m": distance_m,
        "gps_accuracy_m": round(float(gps_accuracy_m), 1) if gps_accuracy_m is not None else None,
        "confirmation_source": confirmation_source,
        "requires_declaration": False,
    }
