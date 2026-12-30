#!/usr/bin/env python3
"""
open-cdu-specs: Deterministic Matched-ATD Normalization, Volumetric Flow & Dew-Point Toolkit
Maintained by CDUCompare (https://cducompare.com/methodology/)
License: MIT (see LICENSE-CODE)
"""

from __future__ import annotations

import argparse
import json
import math
import re
from pathlib import Path
from typing import Any

LPM_TO_US_GPM = 0.264172


def _round1(val: float) -> float:
    return math.floor(val * 10.0 + 0.5 + 1e-12) / 10.0

FLUID_CVOL_KJ_PER_L_K: dict[str, float] = {
    "inhibited_di_water": 4.16,
    "pg25": 4.00,
    "eg25": 3.93,
    "dielectric_hydrocarbon_pao": 1.72,
}

DT_TCS_RE = re.compile(r"dT_TCS\s*=\s*(\d+(?:\.\d+)?)\s*°?C", re.IGNORECASE)
SECONDARY_ATD_POINT_RE = re.compile(
    r"(?<![\d.])([\d,]+(?:\.\d+)?)\s*kW\s*@\s*(\d+(?:\.\d+)?)\s*°?C\s*(?!(?:Air|Refrigerant)\b)ATD(?!\s*\(?\s*(?:air|refrigerant)\b)",
    re.IGNORECASE,
)


def infer_rated_fluid_c_vol(atd_test_condition: str | None) -> float:
    """Infer secondary volumetric heat capacity C_vol [kJ/(L*K)] from the primary rating clause."""
    if not isinstance(atd_test_condition, str) or not atd_test_condition:
        return 4.00
    primary_clause = atd_test_condition.split(";")[0].lower()
    candidates = [
        (4.16, ["100% water", "water only", "treated water", "inhibited water", "inhibited di", "deionized water", "di water"]),
        (4.00, ["pg25", "25% pg", "25% prop", "propylene"]),
        (3.93, ["eg25", "25% eg", "ethylene"]),
    ]
    best_idx = math.inf
    best_c_vol = 4.00
    for c_vol, tokens in candidates:
        for tok in tokens:
            idx = primary_clause.find(tok)
            if idx != -1 and idx < best_idx:
                best_idx = idx
                best_c_vol = c_vol
    return best_c_vol


def extract_vendor_atd_curve_points(model: dict[str, Any]) -> list[tuple[float, float]]:
    """Return sorted vendor-stated (atd_c, kw) operating points for a comparable L2L FWS-water CDU."""
    if (
        not isinstance(model, dict)
        or not model.get("is_same_basis_comparable")
        or model.get("heat_rejection_type") != "L2L"
        or model.get("atd_reference_medium") != "FWS_water"
    ):
        return []

    atd_c = model.get("atd_c")
    q_kw = model.get("rated_capacity_kw_vendor_stated")
    if not isinstance(atd_c, (int, float)) or not math.isfinite(atd_c) or atd_c <= 0:
        return []
    if not isinstance(q_kw, (int, float)) or not math.isfinite(q_kw) or q_kw <= 0:
        return []

    points: dict[float, float] = {round(float(atd_c), 3): float(q_kw)}
    cond = model.get("atd_test_condition")
    if isinstance(cond, str):
        for match in SECONDARY_ATD_POINT_RE.finditer(cond):
            kw = float(match.group(1).replace(",", ""))
            atd = float(match.group(2))
            if math.isfinite(kw) and kw > 0 and math.isfinite(atd) and atd > 0:
                key = round(atd, 3)
                points.setdefault(key, kw)

    return sorted(points.items(), key=lambda pair: pair[0])


def compute_same_basis_l2l_estimate(model: dict[str, Any], target_atd_c: float = 4.0) -> dict[str, Any]:
    """
    Compute matched-ATD reference capacity for an L2L FWS-water CDU without overwriting
    vendor-stated headline ratings.
    """
    if not isinstance(target_atd_c, (int, float)) or not math.isfinite(target_atd_c) or target_atd_c <= 0 or target_atd_c > 40:
        raise ValueError("target_atd_c must be a finite number in (0, 40] °C.")

    q_headline = model.get("rated_capacity_kw_vendor_stated")
    points = extract_vendor_atd_curve_points(model)
    if not points:
        hrt = model.get("heat_rejection_type")
        if hrt == "L2A":
            bucket = "L2A (Air-Referenced ATD)"
        elif hrt in ("L2R", "Two-Phase-DTC"):
            bucket = "L2R / Two-Phase (Refrigerant-Referenced)"
        else:
            bucket = "Uncomparable — ATD unspecified"
        return {
            "comparable": False,
            "bucket": bucket,
            "vendor_stated_kw": q_headline,
            "estimated_kw_at_target_atd": None,
            "hydraulic_cap_kw": None,
            "clamped_by_hydraulics": False,
            "clamped_no_upward_extrapolation": False,
        }

    # 1. Exact native vendor ATD match
    for pt_atd, pt_kw in points:
        if abs(target_atd_c - pt_atd) < 1e-6:
            return {
                "comparable": True,
                "bucket": "Comparable L2L (Exact Native ATD Match)",
                "vendor_stated_kw": q_headline,
                "estimated_kw_at_target_atd": _round1(pt_kw),
                "hydraulic_cap_kw": None,
                "clamped_by_hydraulics": False,
                "clamped_no_upward_extrapolation": False,
            }

    min_atd, min_kw = points[0]
    max_atd, max_kw = points[-1]

    # 2. Piecewise linear interpolation between vendor-tested ATD points
    if min_atd < target_atd_c < max_atd:
        for (low_atd, low_kw), (high_atd, high_kw) in zip(points, points[1:]):
            if low_atd < target_atd_c < high_atd:
                frac = (target_atd_c - low_atd) / (high_atd - low_atd)
                interp_kw = low_kw + frac * (high_kw - low_kw)
                return {
                    "comparable": True,
                    "bucket": "Comparable L2L (Interpolated Vendor ATD Curve)",
                    "vendor_stated_kw": q_headline,
                    "estimated_kw_at_target_atd": _round1(interp_kw),
                    "hydraulic_cap_kw": None,
                    "clamped_by_hydraulics": False,
                    "clamped_no_upward_extrapolation": False,
                }

    # 3. Downward HX conductance derating below lowest published ATD
    if target_atd_c < min_atd:
        derated_kw = min_kw * (target_atd_c / min_atd)
        return {
            "comparable": True,
            "bucket": "Comparable L2L (Downward HX Derating)",
            "vendor_stated_kw": q_headline,
            "estimated_kw_at_target_atd": _round1(derated_kw),
            "hydraulic_cap_kw": None,
            "clamped_by_hydraulics": False,
            "clamped_no_upward_extrapolation": False,
        }

    # 4. Upward ATD scaling with secondary hydraulic pump flow cap
    raw_linear_kw = max_kw * (target_atd_c / max_atd)
    cond = model.get("atd_test_condition")
    dt_match = DT_TCS_RE.search(cond) if isinstance(cond, str) else None
    dt_tcs_rated = float(dt_match.group(1)) if dt_match else None
    max_flow = model.get("max_flow_rate_lpm")

    if isinstance(max_flow, (int, float)) and math.isfinite(max_flow) and max_flow > 0 and dt_tcs_rated and dt_tcs_rated > 0:
        c_vol = infer_rated_fluid_c_vol(cond)
        raw_cap = (max_flow * c_vol * dt_tcs_rated) / 60.0
        effective_cap = max(max_kw, raw_cap)
        clamped = raw_linear_kw > effective_cap + 1e-6
        final_kw = min(raw_linear_kw, effective_cap)
        return {
            "comparable": True,
            "bucket": "Comparable L2L (HX Scaled with Hydraulic Cap)",
            "vendor_stated_kw": q_headline,
            "estimated_kw_at_target_atd": _round1(final_kw),
            "hydraulic_cap_kw": _round1(effective_cap),
            "clamped_by_hydraulics": clamped,
            "clamped_no_upward_extrapolation": False,
        }

    return {
        "comparable": True,
        "bucket": "Comparable L2L (Capped — No Upward Extrapolation)",
        "vendor_stated_kw": q_headline,
        "estimated_kw_at_target_atd": _round1(max_kw),
        "hydraulic_cap_kw": None,
        "clamped_by_hydraulics": False,
        "clamped_no_upward_extrapolation": True,
    }


def compute_secondary_flow(q_liquid_kw: float, delta_t_tcs_c: float, fluid_id: str = "pg25") -> dict[str, float]:
    """Compute single-phase sensible volumetric flow rate in LPM and US GPM."""
    if q_liquid_kw <= 0 or delta_t_tcs_c <= 0:
        raise ValueError("q_liquid_kw and delta_t_tcs_c must be positive.")
    if fluid_id not in FLUID_CVOL_KJ_PER_L_K:
        raise ValueError(f"Unsupported fluid_id: {fluid_id}. Choose from {sorted(FLUID_CVOL_KJ_PER_L_K)}.")
    c_vol = FLUID_CVOL_KJ_PER_L_K[fluid_id]
    lpm = (q_liquid_kw * 60.0) / (c_vol * delta_t_tcs_c)
    return {"lpm": round(lpm, 2), "us_gpm": round(lpm * LPM_TO_US_GPM, 2), "c_vol_kj_per_l_k": c_vol}


def compute_dew_point_magnus_c(dry_bulb_c: float, rh_pct: float) -> float:
    """WMO / Sonntag Magnus-Tetens dew point in °C (b = 17.62, c = 243.12 °C)."""
    if not (0.0 < rh_pct <= 100.0):
        raise ValueError("rh_pct must be in (0, 100].")
    b = 17.62
    c = 243.12
    gamma = math.log(rh_pct / 100.0) + (b * dry_bulb_c) / (c + dry_bulb_c)
    return round((c * gamma) / (b - gamma), 2)


def main() -> None:
    parser = argparse.ArgumentParser(description="Normalize CDU JSON specs to a matched FWS-water ATD target.")
    parser.add_argument("json_file", type=Path, help="Path to JSON array of open-cdu-specs records.")
    parser.add_argument("--target-atd", type=float, default=4.0, help="Target L2L ATD in °C (default: 4.0).")
    args = parser.parse_args()

    records = json.loads(args.json_file.read_text(encoding="utf-8"))
    for rec in records:
        est = compute_same_basis_l2l_estimate(rec, args.target_atd)
        label = f"{est['estimated_kw_at_target_atd']} kW" if est["comparable"] else est["bucket"]
        print(f"{rec['vendor']} | {rec['model']} | Stated: {rec['rated_capacity_kw_vendor_stated']} kW -> @{args.target_atd}°C ATD: {label}")


if __name__ == "__main__":
    main()
