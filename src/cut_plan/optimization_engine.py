"""
Optimization Engine (Component 2) — Fabric width optimization, greige grouping, corner recovery.

Three sub-functions:
  2A — find_optimal_fabric_width()   : calls Math Engine for every width, returns best
  2B — optimize_greige_grouping()    : scenarios A/B/C for grouping items on same greige
  2C — analyze_corner_recovery()     : fitted corner → bag part recovery analysis
"""

import logging

from .math_engine import compute_cut_plan
from .cut_logger import LOG, SEP, BAR, TICK, CROSS, _fmt, _pct

INCHES_PER_METRE_SQ = 39.3701 ** 2  # sq inches per sq metre


# ═══════════════════════════════════════════════════════════════════════════
# 2A — FABRIC WIDTH OPTIMIZER
# ═══════════════════════════════════════════════════════════════════════════

def find_optimal_fabric_width(
    item_type: str,
    size: str,
    ready_width: float,
    ready_length: float,
    ready_drop: float | None,
    shrinkage: dict | None,
    margins: dict,
    greige_factor: float,
    cutting_pattern: str,
    available_widths: list[float],
) -> dict:
    """
    Call Math Engine for every width in available_widths.
    Return full matrix plus optimal (highest efficiency where piece fits).

    Returns
    -------
    dict with keys:
        optimal_width, optimal_efficiency, optimal_result,
        all_results: [{"width": float, "efficiency": float, "fits": bool, "result": dict|None}, ...]
    """
    _dbg = LOG.isEnabledFor(logging.DEBUG)

    if _dbg:
        LOG.debug("")
        LOG.debug(SEP)
        LOG.debug("OPTIMIZER 2A — find_optimal_fabric_width")
        LOG.debug("  Size: %-10s  Item: %-12s  Pattern: %s", size, item_type.upper(), cutting_pattern)
        LOG.debug("  Candidate widths: %s", available_widths)
        LOG.debug("  Total candidates: %d", len(available_widths))
        LOG.debug(SEP)

    all_results = []
    best_result = None
    best_eff = -1.0
    best_width = None

    for fw in available_widths:
        try:
            result = compute_cut_plan(
                item_type=item_type,
                size=size,
                ready_width=ready_width,
                ready_length=ready_length,
                ready_drop=ready_drop,
                shrinkage=shrinkage,
                margins=margins,
                fabric_width=fw,
                greige_factor=greige_factor,
                cutting_pattern=cutting_pattern,
                log_detail=False,
            )
            eff = result["marker_efficiency"]
            all_results.append({
                "width": fw,
                "efficiency": eff,
                "fits": True,
                "repeats": result["repeats"],
                "result": result,
            })
            if eff > best_eff:
                best_eff = eff
                best_width = fw
                best_result = result
        except ValueError:
            all_results.append({
                "width": fw,
                "efficiency": 0.0,
                "fits": False,
                "repeats": 0,
                "result": None,
            })

    if _dbg:
        LOG.debug("")
        LOG.debug("  WIDTH EVALUATION SUMMARY  [%s %s  %s]", size, item_type.upper(), cutting_pattern)
        LOG.debug("  %-8s  %-6s  %-8s  %-10s", "Width\"", "Fits?", "Repeats", "Efficiency")
        LOG.debug("  %-8s  %-6s  %-8s  %-10s", "-------", "-----", "-------", "----------")
        for r in all_results:
            tick = TICK if r["fits"] else CROSS
            eff_str = _pct(r["efficiency"]) if r["fits"] else "—"
            LOG.debug("  %-8s  %-6s  %-8s  %s",
                      f"{r['width']:g}\"", tick, r["repeats"] if r["fits"] else "—", eff_str)
        LOG.debug("")
        if best_width is not None:
            LOG.debug("  OPTIMAL: %g\" → efficiency = %s  (repeats = %d, mtr_req = %s m)",
                      best_width, _pct(best_eff), best_result["repeats"],
                      _fmt(best_result["mtr_required"]))
        else:
            LOG.debug("  %s No width fits — all candidates rejected", CROSS)
        LOG.debug(SEP)

    return {
        "optimal_width": best_width,
        "optimal_efficiency": best_eff if best_eff > 0 else None,
        "optimal_result": best_result,
        "all_results": all_results,
    }


# ═══════════════════════════════════════════════════════════════════════════
# 2B — GREIGE GROUPING OPTIMIZER
# ═══════════════════════════════════════════════════════════════════════════

def optimize_greige_grouping(
    size: str,
    items_config: list[dict],
    available_widths: list[float],
    greige_factor: float,
    order_qty: int,
) -> dict:
    """
    Evaluate greige grouping scenarios for a given size.

    Parameters
    ----------
    size : str
    items_config : list[dict]
        Each dict has: item_type, ready_width, ready_length, ready_drop,
        shrinkage, margins, cutting_pattern, component_count
    available_widths : list[float]
    greige_factor : float
    order_qty : int

    Returns
    -------
    dict with scenario_A (grouped), scenario_B (per-item optimal), scenario_C (hybrid)
    """
    _dbg = LOG.isEnabledFor(logging.DEBUG)

    if _dbg:
        LOG.debug("")
        LOG.debug(SEP)
        LOG.debug("OPTIMIZER 2B — optimize_greige_grouping")
        LOG.debug("  Size: %s  |  order_qty: %d  |  greige_factor: %s",
                  size, order_qty, _fmt(greige_factor))
        LOG.debug("  Items: %s", [c["item_type"] for c in items_config])
        LOG.debug("  Available widths: %s", available_widths)
        LOG.debug(SEP)

    # ── Per-item optimal widths (used by B and C) ────────────────────────
    per_item_optimals = {}
    for item_cfg in items_config:
        opt = find_optimal_fabric_width(
            item_type=item_cfg["item_type"],
            size=size,
            ready_width=item_cfg["ready_width"],
            ready_length=item_cfg["ready_length"],
            ready_drop=item_cfg.get("ready_drop"),
            shrinkage=item_cfg.get("shrinkage"),
            margins=item_cfg["margins"],
            greige_factor=greige_factor,
            cutting_pattern=item_cfg["cutting_pattern"],
            available_widths=available_widths,
        )
        per_item_optimals[item_cfg["item_type"]] = opt

    # ── Scenario B: each item uses its own optimal width ─────────────────
    if _dbg:
        LOG.debug("")
        LOG.debug(BAR)
        LOG.debug("SCENARIO B — Per-item optimal widths")

    scenario_b_items = []
    scenario_b_total_mtr = 0.0
    scenario_b_widths = set()
    for item_cfg in items_config:
        opt = per_item_optimals[item_cfg["item_type"]]
        if opt["optimal_result"] is None:
            if _dbg:
                LOG.debug("  %s %s: no fitting width found — skipped", CROSS, item_cfg["item_type"])
            continue
        comp_count = item_cfg.get("component_count", 1)
        mtr_per_set = opt["optimal_result"]["mtr_required"] * comp_count
        scenario_b_total_mtr += mtr_per_set
        scenario_b_widths.add(opt["optimal_width"])
        scenario_b_items.append({
            "item_type": item_cfg["item_type"],
            "width": opt["optimal_width"],
            "efficiency": opt["optimal_efficiency"],
            "mtr_per_set": mtr_per_set,
        })
        if _dbg:
            LOG.debug("  %s  optimal_width=%g\"  efficiency=%s  mtr/piece=%s m  count×%d  mtr/set=%s m",
                      item_cfg["item_type"].upper(), opt["optimal_width"],
                      _pct(opt["optimal_efficiency"]),
                      _fmt(opt["optimal_result"]["mtr_required"]),
                      comp_count, _fmt(mtr_per_set))

    scenario_b = {
        "description": "Per-item optimal widths",
        "items": scenario_b_items,
        "total_mtr_per_set": scenario_b_total_mtr,
        "greige_sku_count": len(scenario_b_widths),
        "widths_used": sorted(scenario_b_widths),
    }

    if _dbg:
        LOG.debug("  → total_mtr_per_set = %s m  |  greige_SKUs = %d  |  widths = %s",
                  _fmt(scenario_b_total_mtr), len(scenario_b_widths), sorted(scenario_b_widths))

    # ── Scenario A: all items on same width ──────────────────────────────
    if _dbg:
        LOG.debug("")
        LOG.debug(BAR)
        LOG.debug("SCENARIO A — All items grouped on one width")
        LOG.debug("  Trying each candidate width to find the one with lowest total MTR ...")

    best_scenario_a = None
    for candidate_width in available_widths:
        total_mtr = 0.0
        all_fit = True
        items_detail = []
        for item_cfg in items_config:
            try:
                result = compute_cut_plan(
                    item_type=item_cfg["item_type"],
                    size=size,
                    ready_width=item_cfg["ready_width"],
                    ready_length=item_cfg["ready_length"],
                    ready_drop=item_cfg.get("ready_drop"),
                    shrinkage=item_cfg.get("shrinkage"),
                    margins=item_cfg["margins"],
                    fabric_width=candidate_width,
                    greige_factor=greige_factor,
                    cutting_pattern=item_cfg["cutting_pattern"],
                    log_detail=False,
                )
                comp_count = item_cfg.get("component_count", 1)
                mtr = result["mtr_required"] * comp_count
                total_mtr += mtr
                items_detail.append({
                    "item_type": item_cfg["item_type"],
                    "width": candidate_width,
                    "efficiency": result["marker_efficiency"],
                    "mtr_per_set": mtr,
                })
            except ValueError:
                all_fit = False
                if _dbg:
                    LOG.debug("  width=%g\"  %s %s does not fit — skip",
                              candidate_width, CROSS, item_cfg["item_type"])
                break

        if not all_fit:
            continue

        if _dbg:
            eff_list = "  ".join(f"{d['item_type']}={_pct(d['efficiency'])}" for d in items_detail)
            LOG.debug("  width=%g\"  all fit  total_mtr=%s m  [%s]",
                      candidate_width, _fmt(total_mtr), eff_list)

        if best_scenario_a is None or total_mtr < best_scenario_a["total_mtr_per_set"]:
            if _dbg and best_scenario_a is not None:
                LOG.debug("    → new best (%s m < %s m)",
                          _fmt(total_mtr), _fmt(best_scenario_a["total_mtr_per_set"]))
            best_scenario_a = {
                "description": f"All items grouped on {candidate_width}\" fabric",
                "items": items_detail,
                "total_mtr_per_set": total_mtr,
                "greige_sku_count": 1,
                "widths_used": [candidate_width],
            }

    scenario_a = best_scenario_a or {
        "description": "No single width fits all items",
        "items": [],
        "total_mtr_per_set": None,
        "greige_sku_count": None,
        "widths_used": [],
    }

    if _dbg:
        if scenario_a["total_mtr_per_set"] is not None:
            LOG.debug("  → BEST: width=%g\"  total_mtr=%s m",
                      scenario_a["widths_used"][0], _fmt(scenario_a["total_mtr_per_set"]))
        else:
            LOG.debug("  %s No single width can fit all items (Scenario A failed)", CROSS)

    # ── Scenario C: hybrid ───────────────────────────────────────────────
    scenario_c = _build_hybrid_scenario(
        items_config, per_item_optimals, scenario_a, scenario_b,
        size, greige_factor, available_widths
    )

    # ── MTR delta vs Scenario A ──────────────────────────────────────────
    if scenario_a.get("total_mtr_per_set") is not None:
        base_mtr = scenario_a["total_mtr_per_set"]
        for scenario in [scenario_b, scenario_c]:
            if scenario.get("total_mtr_per_set") is not None:
                scenario["mtr_delta_vs_a"] = scenario["total_mtr_per_set"] - base_mtr
            else:
                scenario["mtr_delta_vs_a"] = None

    if _dbg:
        LOG.debug("")
        LOG.debug(BAR)
        LOG.debug("SCENARIO COMPARISON SUMMARY  [%s]", size)
        LOG.debug("  %-12s  %-12s  %-12s  %-8s  %s",
                  "Scenario", "Total MTR", "Δ vs A", "SKUs", "Widths")
        LOG.debug("  %-12s  %-12s  %-12s  %-8s  %s",
                  "--------", "---------", "------", "----", "------")
        for lbl, scn in [("A (grouped)", scenario_a), ("B (per-item)", scenario_b), ("C (hybrid)", scenario_c)]:
            total = _fmt(scn["total_mtr_per_set"]) + " m" if scn["total_mtr_per_set"] is not None else "FAILED"
            delta = ""
            if scn.get("mtr_delta_vs_a") is not None:
                delta = f"{scn['mtr_delta_vs_a']:+.6f} m"
            skus = str(scn.get("greige_sku_count") or "—")
            widths = str(scn.get("widths_used") or "—")
            LOG.debug("  %-12s  %-12s  %-12s  %-8s  %s", lbl, total, delta, skus, widths)
        LOG.debug(SEP)

    return {
        "scenario_A": scenario_a,
        "scenario_B": scenario_b,
        "scenario_C": scenario_c,
    }


def _build_hybrid_scenario(
    items_config, per_item_optimals, scenario_a, scenario_b,
    size, greige_factor, available_widths
):
    """Build hybrid scenario: group most items, split the biggest outlier."""
    _dbg = LOG.isEnabledFor(logging.DEBUG)

    if _dbg:
        LOG.debug("")
        LOG.debug(BAR)
        LOG.debug("SCENARIO C — Hybrid (group most items, split the biggest efficiency outlier)")

    if scenario_a.get("total_mtr_per_set") is None:
        if _dbg:
            LOG.debug("  Scenario A failed → Hybrid inherits Scenario B values")
        return {
            "description": "Hybrid not possible (scenario A failed)",
            "items": scenario_b.get("items", []),
            "total_mtr_per_set": scenario_b.get("total_mtr_per_set"),
            "greige_sku_count": scenario_b.get("greige_sku_count"),
            "widths_used": scenario_b.get("widths_used", []),
        }

    grouped_width = scenario_a["widths_used"][0] if scenario_a["widths_used"] else None
    if grouped_width is None:
        return scenario_b

    # Find which item benefits most from its own width
    if _dbg:
        LOG.debug("  Grouped width (from Scenario A): %g\"", grouped_width)
        LOG.debug("  Efficiency gaps (optimal − grouped) per item:")

    biggest_gap_item = None
    biggest_gap = 0.0
    for item_a in scenario_a["items"]:
        itype = item_a["item_type"]
        opt = per_item_optimals.get(itype)
        if opt and opt["optimal_efficiency"] is not None:
            gap = opt["optimal_efficiency"] - item_a["efficiency"]
            if _dbg:
                LOG.debug("    %s: grouped_eff=%s  optimal_eff=%s  gap=%+.4f%%",
                          itype, _pct(item_a["efficiency"]),
                          _pct(opt["optimal_efficiency"]), gap * 100)
            if gap > biggest_gap:
                biggest_gap = gap
                biggest_gap_item = itype

    if biggest_gap_item is None or biggest_gap < 0.01:
        if _dbg:
            LOG.debug("  No significant efficiency gap (max gap = %+.4f%%) → Hybrid = Grouped",
                      biggest_gap * 100)
        return {
            "description": "Hybrid = same as grouped (no significant efficiency gap)",
            "items": scenario_a["items"],
            "total_mtr_per_set": scenario_a["total_mtr_per_set"],
            "greige_sku_count": scenario_a["greige_sku_count"],
            "widths_used": scenario_a["widths_used"],
        }

    if _dbg:
        LOG.debug("  → Splitting %s (gap = %+.4f%%) to its optimal width",
                  biggest_gap_item, biggest_gap * 100)

    # Build hybrid: outlier item uses its optimal, rest use grouped width
    hybrid_items = []
    hybrid_mtr = 0.0
    hybrid_widths = set()
    for item_cfg in items_config:
        itype = item_cfg["item_type"]
        if itype == biggest_gap_item:
            opt = per_item_optimals[itype]
            comp_count = item_cfg.get("component_count", 1)
            mtr = opt["optimal_result"]["mtr_required"] * comp_count
            hybrid_items.append({
                "item_type": itype,
                "width": opt["optimal_width"],
                "efficiency": opt["optimal_efficiency"],
                "mtr_per_set": mtr,
                "note": "split from group (optimal)",
            })
            hybrid_widths.add(opt["optimal_width"])
            if _dbg:
                LOG.debug("  %s [SPLIT] optimal_width=%g\"  efficiency=%s  mtr/set=%s m",
                          itype, opt["optimal_width"], _pct(opt["optimal_efficiency"]), _fmt(mtr))
        else:
            try:
                result = compute_cut_plan(
                    item_type=item_cfg["item_type"],
                    size=size,
                    ready_width=item_cfg["ready_width"],
                    ready_length=item_cfg["ready_length"],
                    ready_drop=item_cfg.get("ready_drop"),
                    shrinkage=item_cfg.get("shrinkage"),
                    margins=item_cfg["margins"],
                    fabric_width=grouped_width,
                    greige_factor=greige_factor,
                    cutting_pattern=item_cfg["cutting_pattern"],
                    log_detail=False,
                )
                comp_count = item_cfg.get("component_count", 1)
                mtr = result["mtr_required"] * comp_count
                hybrid_items.append({
                    "item_type": itype,
                    "width": grouped_width,
                    "efficiency": result["marker_efficiency"],
                    "mtr_per_set": mtr,
                })
                hybrid_widths.add(grouped_width)
                if _dbg:
                    LOG.debug("  %s [grouped] width=%g\"  efficiency=%s  mtr/set=%s m",
                              itype, grouped_width, _pct(result["marker_efficiency"]), _fmt(mtr))
            except ValueError:
                if _dbg:
                    LOG.debug("  %s [grouped] %s does not fit at %g\" — skipped",
                              CROSS, itype, grouped_width)
                continue

        hybrid_mtr += hybrid_items[-1]["mtr_per_set"]

    if _dbg:
        LOG.debug("  → Hybrid total_mtr = %s m  |  SKUs = %d  |  widths = %s",
                  _fmt(hybrid_mtr), len(hybrid_widths), sorted(hybrid_widths))

    return {
        "description": f"Hybrid: {biggest_gap_item} split to optimal, rest grouped on {grouped_width}\"",
        "items": hybrid_items,
        "total_mtr_per_set": hybrid_mtr,
        "greige_sku_count": len(hybrid_widths),
        "widths_used": sorted(hybrid_widths),
    }


# ═══════════════════════════════════════════════════════════════════════════
# 2C — CORNER RECOVERY ANALYZER
# ═══════════════════════════════════════════════════════════════════════════

def analyze_corner_recovery(
    fitted_cut_drop: float,
    bag_spec: dict | None = None,
) -> dict:
    """
    Analyze whether the corner cutouts from a fitted sheet can be recovered
    as bag parts (or other small components).

    Parameters
    ----------
    fitted_cut_drop : float
        The cut_drop dimension of the fitted sheet (inches).
    bag_spec : dict | None
        Spec for the bag part: {"cut_width": float, "cut_length": float}
        If None, just reports corner dimensions without recovery analysis.

    Returns
    -------
    dict with:
        corner_sq_in, corner_dimensions, recoverable, recovery_component,
        waste_per_piece_m, flag
    """
    _dbg = LOG.isEnabledFor(logging.DEBUG)

    corner_side = fitted_cut_drop
    corner_area = corner_side * corner_side
    total_corner_area = 4 * corner_area  # 4 corners per fitted sheet
    waste_m = total_corner_area / INCHES_PER_METRE_SQ

    if _dbg:
        LOG.debug("")
        LOG.debug(SEP)
        LOG.debug("OPTIMIZER 2C — analyze_corner_recovery")
        LOG.debug("  fitted_cut_drop = %s\"", _fmt(fitted_cut_drop))
        LOG.debug("")
        LOG.debug("  CORNER DIMENSIONS")
        LOG.debug("  corner_side       = cut_drop = %s\"", _fmt(corner_side))
        LOG.debug("  corner_area       = cut_drop² = %s² = %s sq-in",
                  _fmt(corner_side), _fmt(corner_area))
        LOG.debug("  total_corner_area = 4 × corner_area = 4 × %s = %s sq-in",
                  _fmt(corner_area), _fmt(total_corner_area))
        LOG.debug("  waste_per_piece   = total_corner_area / INCHES_PER_METRE_SQ")
        LOG.debug("                    = %s / %s = %s m²",
                  _fmt(total_corner_area), _fmt(INCHES_PER_METRE_SQ), _fmt(waste_m))

    result = {
        "corner_sq_in": corner_area,
        "corner_dimensions": (corner_side, corner_side),
        "total_corner_area_sq_in": total_corner_area,
        "waste_per_piece_m": waste_m,
        "recoverable": False,
        "recovery_component": None,
        "recovery_type": None,   # "single" | "paired" | None
        "corners_used": 0,       # 1 for single, 2 for paired
        "flag": None,
    }

    if bag_spec is not None:
        bag_w = bag_spec["cut_width"]
        bag_l = bag_spec["cut_length"]

        # Single corner check: bag fits in one cut_drop × cut_drop square
        fits_single = bag_w <= corner_side and bag_l <= corner_side

        # Paired corner check: 2 corners placed side-by-side → 2*cut_drop × cut_drop
        # bag must fit with short side ≤ cut_drop and long side ≤ 2*cut_drop
        pair_long = 2 * corner_side
        fits_paired = (min(bag_w, bag_l) <= corner_side and
                       max(bag_w, bag_l) <= pair_long)

        if _dbg:
            LOG.debug("")
            LOG.debug("  BAG PART FIT CHECK")
            LOG.debug("  bag_spec: cut_width=%s\"  cut_length=%s\"", _fmt(bag_w), _fmt(bag_l))
            LOG.debug("  single corner : %s\" × %s\"", _fmt(corner_side), _fmt(corner_side))
            LOG.debug("  paired corners: %s\" × %s\"  (2 corners side-by-side)",
                      _fmt(pair_long), _fmt(corner_side))
            LOG.debug("  Single fit (%s×%s in %s×%s): %s",
                      _fmt(bag_w), _fmt(bag_l), _fmt(corner_side), _fmt(corner_side),
                      TICK if fits_single else CROSS)
            LOG.debug("  Paired fit (short≤%s, long≤%s): %s",
                      _fmt(corner_side), _fmt(pair_long),
                      TICK if fits_paired else CROSS)

        if fits_single:
            result["recoverable"]      = True
            result["recovery_component"] = "bag_part"
            result["recovery_type"]    = "single"
            result["corners_used"]     = 1
            result["flag"] = (
                f"Single corner {corner_side:.1f}\" × {corner_side:.1f}\" "
                f"can accommodate bag part {bag_w:.1f}\" × {bag_l:.1f}\""
            )
            if _dbg:
                LOG.debug("  %s RECOVERABLE (single corner)", TICK)
        elif fits_paired:
            result["recoverable"]      = True
            result["recovery_component"] = "bag_part"
            result["recovery_type"]    = "paired"
            result["corners_used"]     = 2
            result["flag"] = (
                f"Paired corners {pair_long:.0f}\" × {corner_side:.1f}\" "
                f"can accommodate bag part {bag_w:.1f}\" × {bag_l:.1f}\""
            )
            if _dbg:
                LOG.debug("  %s RECOVERABLE (paired corners — 2 corners joined)", TICK)
        else:
            result["flag"] = (
                f"Paired corners {pair_long:.0f}\" × {corner_side:.1f}\" "
                f"too small for bag part {bag_w:.1f}\" × {bag_l:.1f}\""
            )
            if _dbg:
                LOG.debug("  %s NOT RECOVERABLE — bag part too large even for paired corners",
                          CROSS)

        if _dbg:
            LOG.debug("  flag: %s", result["flag"])
    else:
        if _dbg:
            LOG.debug("  No bag_spec provided — recovery analysis skipped")

    if _dbg:
        LOG.debug(SEP)

    return result
