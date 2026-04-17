"""
Planning Agent (Component 3) — Exhaustive Search Engine.

Replaces the A/B/C scenario paradigm with a true exhaustive search:
  - Enumerates ALL valid (orientation × width) choices per item
  - Assembles ALL groupings via cartesian product
  - Ranks by MTR ASC → efficiency DESC → waste ASC
  - Returns both user-requested view and globally optimal view
  - No changes to math_engine.py, optimization_engine.py, or rule_book.py
"""

import copy
import logging
import math
from itertools import product as _iproduct

from .math_engine import compute_cut_plan
from .optimization_engine import find_optimal_fabric_width, analyze_corner_recovery
from .rule_book import load_rule_book, resolve_margins
from .cut_logger import LOG, SEP, BAR, TICK, CROSS, _fmt, _pct

_VALID_SIZES = {"TWIN", "TWIN_XL", "FULL", "QUEEN", "KING", "CAL_KING", "SPC", "KPC"}
_VALID_FABRIC_TYPES = {"solid", "pattern"}
_VALID_UNITS = {"inches", "cm"}
_BAG_ITEM_TYPES = {"bag_part", "bag_front", "bag_back"}
_SPEC_PARAMS = {"hem_type", "construction", "elastic_type"}

CM_PER_INCH = 2.54
_FLOAT_RTOL = 1e-9   # relative tolerance for float equality checks


# ═══════════════════════════════════════════════════════════════════════════
# PUBLIC API
# ═══════════════════════════════════════════════════════════════════════════

def plan_cut(
    size: str,
    items: dict,
    greige_factor: float,
    greige_shrinkage: dict,
    fabric_type: str,
    order_qty: int,
    ready_shrinkage: dict | None = None,
    available_widths: list | None = None,
    optimal_widths: list | None = None,
    limit: int | None = 100,
    scenario_override: str | None = None,
    units: str = "inches",
    rule_book: dict | None = None,
    run_label: str | None = None,
) -> dict:
    """
    Plan fabric cutting by exhaustive search over all (orientation × width) combinations.

    Parameters
    ----------
    size : str
        "TWIN" | "TWIN_XL" | "FULL" | "QUEEN" | "KING" | "CAL_KING" | "SPC" | "KPC"
    items : dict
        Keyed by item_type. Each value: ready_width, ready_length, ready_drop (optional),
        component_count (default 1), orientation (optional hint), and spec params
        (hem_type, construction, elastic_type).
    greige_factor : float
        Ratio of finished to greige fabric width (e.g. 0.95).
    greige_shrinkage : dict
        Stage 1 shrinkage {"width": float, "length": float}. Mandatory.
    fabric_type : str
        "solid" | "pattern"
    order_qty : int
        Used informational only (in recommendation reason). Does NOT restrict scenarios.
    ready_shrinkage : dict | None
        Stage 2 shrinkage. Defaults to no-op {1.0, 1.0}.
    available_widths : list[float] | None
        Widths for the user-requested path (in user's units). None → default 100"–150".
    optimal_widths : list[float] | None
        Widths for the globally optimal path (in user's units). None → default 100"–150".
        Use a broader range to find the true optimum regardless of ordering constraints.
    limit : int | None
        Max entries in all_combinations lists after sorting. None = unlimited.
    scenario_override : str | None
        "A" → restrict recommendation to grouped (1 SKU) combinations.
    units : str
        "inches" | "cm". Input dimensions and output dimensions. MTR values always metres.
    rule_book : dict | None
        Pre-loaded rule book. Loaded from file if None.

    Returns
    -------
    dict with: user_requested, optimal, ranked_results, recommendation,
               plus legacy keys: selected_scenario, scenario_used, all_scenarios,
               item_details, warnings, fallback_applied
    """
    _validate_inputs(size, fabric_type, units, items)

    if rule_book is None:
        rule_book = load_rule_book()

    warnings_list = []
    _dbg = LOG.isEnabledFor(logging.DEBUG)

    if _dbg:
        LOG.debug("")
        LOG.debug(BAR)
        if run_label:
            LOG.debug("  %s", run_label)
        LOG.debug("PLANNING AGENT — plan_cut (exhaustive search)")
        LOG.debug("  Size: %-10s  fabric_type: %-8s  order_qty: %d  units: %s",
                  size, fabric_type, order_qty, units)
        LOG.debug(BAR)

    # ── 1. Input normalization ────────────────────────────────────────────────
    items_in         = _convert_items_to_inches(items, units)
    user_widths      = _generate_widths(available_widths, units)
    opt_widths       = _generate_widths(optimal_widths, units)   # default 100–150 if None
    combined_shrink  = _combine_shrinkage(greige_shrinkage, ready_shrinkage)

    if _dbg:
        LOG.debug("")
        LOG.debug(BAR)
        LOG.debug("INPUTS")
        LOG.debug("  greige_factor   = %s", _fmt(greige_factor))
        LOG.debug("  combined shrink = width=%s  length=%s",
                  _fmt(combined_shrink["width"]), _fmt(combined_shrink["length"]))
        LOG.debug("  user_widths     = %s  (%d widths)", user_widths, len(user_widths))
        LOG.debug("  opt_widths      = %d widths  (100\"–150\" default? %s)",
                  len(opt_widths), optimal_widths is None)
        LOG.debug("  limit           = %s", limit)

    # ── 2. Resolve margins for each item ─────────────────────────────────────
    config_map = {}
    for item_type, spec in items_in.items():
        sp = _extract_spec_params(spec)
        margins = spec.get("margins_override") or resolve_margins(item_type, size, rule_book=rule_book, **sp)
        cc = spec.get("component_count", 1)
        if not isinstance(cc, (int, float)) or cc < 1:
            raise ValueError(
                f"component_count for {item_type!r} must be a number >= 1, got {cc!r}"
            )
        config_map[item_type] = {
            "ready_width":      spec["ready_width"],
            "ready_length":     spec["ready_length"],
            "ready_drop":       spec.get("ready_drop"),
            "shrinkage":        combined_shrink,
            "margins":          margins,
            "component_count":  cc,
            "user_orientation": spec.get("orientation"),
            "separate_cloth":   bool(spec.get("separate_cloth", False)),
        }

    if _dbg:
        LOG.debug("")
        LOG.debug(BAR)
        LOG.debug("MARGINS RESOLVED")
        for it, cfg in config_map.items():
            LOG.debug("  %s: user_orientation=%s  margins=%s",
                      it.upper(), cfg["user_orientation"] or "None", cfg["margins"])

    # ── 2b. Separate corner-recovery bags from the width search ──────────────
    # Bags are cut from fitted corner cutouts by default — exclude from search.
    # Only include in width search if: (a) separate_cloth=True, or (b) no fitted.
    _has_fitted = "fitted" in config_map
    bag_corner_map = {
        it: cfg for it, cfg in config_map.items()
        if it in _BAG_ITEM_TYPES and not cfg["separate_cloth"] and _has_fitted
    }
    search_map = {it: cfg for it, cfg in config_map.items() if it not in bag_corner_map}

    if _dbg:
        LOG.debug("")
        LOG.debug(BAR)
        if bag_corner_map:
            LOG.debug("BAG ITEMS — from fitted corner cutouts (excluded from width search)")
            for it in bag_corner_map:
                LOG.debug("  %s", it.upper())
        _bag_fresh_log = [it for it in config_map if it in _BAG_ITEM_TYPES and it not in bag_corner_map]
        if _bag_fresh_log:
            LOG.debug("BAG ITEMS — fresh cloth (separate_cloth=True or no fitted)")
            for it in _bag_fresh_log:
                LOG.debug("  %s", it.upper())

    # ── 3. Enumerate valid (orientation, width) choices per item ──────────────
    same_widths = (sorted(user_widths) == sorted(opt_widths))

    full_choices_user = {
        it: _enumerate_item_choices(it, size, cfg, greige_factor, user_widths)
        for it, cfg in search_map.items()
    }
    if same_widths:
        full_choices_opt = full_choices_user
    else:
        full_choices_opt = {
            it: _enumerate_item_choices(it, size, cfg, greige_factor, opt_widths)
            for it, cfg in search_map.items()
        }

    if _dbg:
        LOG.debug("")
        LOG.debug(BAR)
        LOG.debug("CHOICES ENUMERATED")
        for it, choices in full_choices_user.items():
            LOG.debug("  %s: %d valid choices on user_widths", it.upper(), len(choices))
        if not same_widths:
            for it, choices in full_choices_opt.items():
                LOG.debug("  %s: %d valid choices on opt_widths", it.upper(), len(choices))

    # ── 4. Filter user-requested view by user-specified orientations ──────────
    user_choices, fallback_applied = _filter_choices_for_user(
        full_choices_user, search_map, warnings_list
    )

    # ── 5. Deduplication check ────────────────────────────────────────────────
    has_user_orientation = any(
        search_map[it].get("user_orientation") is not None for it in search_map
    )
    share_search = (not has_user_orientation) and same_widths

    # ── 6. Exhaustive search ──────────────────────────────────────────────────
    component_counts = {it: cfg["component_count"] for it, cfg in search_map.items()}
    user_combos = _exhaustive_search(user_choices, component_counts)

    if share_search:
        opt_combos = user_combos
    else:
        opt_combos = _exhaustive_search(full_choices_opt, component_counts)

    if _dbg:
        LOG.debug("")
        LOG.debug(BAR)
        LOG.debug("EXHAUSTIVE SEARCH RESULTS")
        LOG.debug("  user_requested combos: %d  (best MTR: %s m)",
                  len(user_combos),
                  _fmt(user_combos[0]["total_mtr_per_set"]) if user_combos else "—")
        if not share_search:
            LOG.debug("  optimal combos      : %d  (best MTR: %s m)",
                      len(opt_combos),
                      _fmt(opt_combos[0]["total_mtr_per_set"]) if opt_combos else "—")
        else:
            LOG.debug("  optimal combos      : shared (identical to user_requested)")

    # Raise if globally optimal finds nothing at all — identify the blocking item(s)
    if not opt_combos:
        empty_items = [it for it, ch in full_choices_opt.items() if not ch]
        detail = f" Items with no valid choice: {empty_items}." if empty_items else ""
        raise ValueError(
            f"No valid orientation/width combination found for size {size!r}.{detail} "
            f"Check that optimal_widths are large enough."
        )

    # ── 7. Best combos ────────────────────────────────────────────────────────
    user_best = user_combos[0] if user_combos else None
    opt_best  = opt_combos[0]

    # ── 8. Item details for best combos ──────────────────────────────────────
    user_item_details = _compute_item_details_from_combo(
        size, user_best, config_map, greige_factor
    )
    if share_search:
        opt_item_details = user_item_details
    else:
        opt_item_details = _compute_item_details_from_combo(
            size, opt_best, config_map, greige_factor
        )

    # ── 9. Ranked results (computed in inches before cm conversion) ───────────
    user_widths_set = set(user_widths)
    user_combos_for_rank = user_combos[:limit] if limit is not None else user_combos
    opt_combos_for_rank  = opt_combos[:limit]  if limit is not None else opt_combos

    ranked_results = _build_ranked_results(
        user_combos_for_rank, opt_combos_for_rank, user_widths_set, limit
    )

    # ── 10. Recommendation ────────────────────────────────────────────────────
    ranked_for_rec = ranked_results
    override_a_no_grouped = False
    if scenario_override == "A":
        grouped = [r for r in ranked_results if r["greige_sku_count"] == 1]
        if grouped:
            ranked_for_rec = grouped
        else:
            # No single-width combo exists — flag so reason reflects reality
            override_a_no_grouped = True
            warnings_list.append(
                "[OVERRIDE_FALLBACK] scenario_override='A' requested grouped (1 SKU) but no "
                "single-width combination fits all items; showing best available result instead."
            )

    recommendation = _build_recommendation(
        ranked_for_rec, user_best, opt_best, scenario_override, order_qty,
        fallback_applied=fallback_applied,
        override_a_no_grouped=override_a_no_grouped,
    )

    # ── 11. Item details for the recommendation combo ─────────────────────────
    # recommendation["result"] is ranked_for_rec[0], which may differ from user_best/opt_best
    # (e.g. when scenario_override="A" selects a grouped combo).
    rec_combo_raw = ranked_for_rec[0] if ranked_for_rec else None
    if rec_combo_raw is None:
        rec_item_details_raw = {}
    else:
        rec_key = _make_combo_key(rec_combo_raw)
        if user_best and _make_combo_key(user_best) == rec_key:
            rec_item_details_raw = user_item_details
        elif _make_combo_key(opt_best) == rec_key:
            rec_item_details_raw = opt_item_details
        else:
            # Rare case (scenario_override picks a different combo); find and compute
            original = None
            for c in opt_combos:
                if _make_combo_key(c) == rec_key:
                    original = c
                    break
            if original is None:
                for c in (user_combos or []):
                    if _make_combo_key(c) == rec_key:
                        original = c
                        break
            rec_item_details_raw = _compute_item_details_from_combo(
                size, original, config_map, greige_factor
            )

    # ── 12. ORIENTATION_DELTA warnings ────────────────────────────────────────
    _emit_orientation_delta_warnings(
        user_best, opt_best, config_map, warnings_list
    )

    # ── 13. cm conversion for all output structures ────────────────────────────
    if units == "cm":
        user_item_details  = {k: _convert_result_dims_out(v) for k, v in user_item_details.items()}
        opt_item_details   = {k: _convert_result_dims_out(v) for k, v in opt_item_details.items()}
        rec_details_out    = {k: _convert_result_dims_out(v) for k, v in rec_item_details_raw.items()}
        user_combos_out    = [_convert_combo_dims_out(c) for c in user_combos_for_rank]
        opt_combos_out     = [_convert_combo_dims_out(c) for c in opt_combos_for_rank]
        user_best_out      = _convert_combo_dims_out(user_best) if user_best else None
        opt_best_out       = _convert_combo_dims_out(opt_best)
        ranked_out         = [_convert_ranked_entry_dims_out(r) for r in ranked_results]
        rec_result_out     = _convert_combo_dims_out(recommendation["result"]) if recommendation.get("result") else None
        opt_widths_out     = [_convert_dim_out(w, "cm") for w in opt_widths]
    else:
        rec_details_out    = rec_item_details_raw
        user_combos_out    = user_combos_for_rank
        opt_combos_out     = opt_combos_for_rank
        user_best_out      = user_best
        opt_best_out       = opt_best
        ranked_out         = ranked_results
        rec_result_out     = recommendation.get("result")
        opt_widths_out     = opt_widths

    # ── 13. Legacy backwards-compat keys ─────────────────────────────────────
    legacy_selected    = _repack_legacy_scenario(rec_result_out)
    legacy_all_scen    = _build_legacy_all_scenarios(opt_combos_out)
    legacy_scenario_used = _combo_label_to_abc(
        rec_result_out, len(config_map)
    ) if rec_result_out else "unknown"

    # Legacy item_details — recommendation's details (already converted)
    legacy_item_details = rec_details_out

    # ── 14. Bag items — corner recovery or fresh cloth fallback ─────────────
    # Bags in bag_corner_map were excluded from the width search.
    # Now: check if they fit in fitted corner cutouts; fall back to fresh cloth if not.
    if bag_corner_map:
        # Always use raw (inches) cut_drop for geometry — rec_item_details_raw is pre-conversion
        _fitted_raw = (rec_item_details_raw or {}).get("fitted")
        _cut_drop   = _fitted_raw.get("cut_drop") if _fitted_raw else None

        _ref_w         = user_widths[0] if user_widths else 100.0
        _corners_avail = 4
        _corners_total = 4
        _fresh_mtr_ttl = 0.0
        # log entry: (bag_type, cloth_source, cut_w_in, cut_l_in, recovery_dict_or_None, orig_mtr_set)
        _bag_log: list = []
        _bag_details_in: dict = {}   # item_type → detail dict (inches)
        _bag_combo_out:  list = []   # combo entries to append to rec_result_out

        # Process largest bag first so the wider panel gets first pick of the corner budget
        _sorted_bags = sorted(
            bag_corner_map,
            key=lambda k: bag_corner_map[k]["ready_width"] * bag_corner_map[k]["ready_length"],
            reverse=True,
        )

        for _bt in _sorted_bags:
            _bcfg = bag_corner_map[_bt]
            _cc   = _bcfg["component_count"]

            # Compute cut dimensions (any width gives the same cut_w / cut_l for a bag)
            try:
                _bcut = compute_cut_plan(
                    item_type=_bt, size=size,
                    ready_width=_bcfg["ready_width"],
                    ready_length=_bcfg["ready_length"],
                    ready_drop=None,
                    shrinkage=_bcfg["shrinkage"],
                    margins=_bcfg["margins"],
                    fabric_width=_ref_w,
                    greige_factor=greige_factor,
                    cutting_pattern="L/L",
                    log_detail=False,
                )
            except ValueError:
                continue

            _cw, _cl       = _bcut["cut_width"], _bcut["cut_length"]
            _orig_mtr_pc   = _bcut["mtr_required"]
            _recovered     = False
            _recovery_dict = None

            if _cut_drop and _cut_drop > 0:
                _recovery_dict = analyze_corner_recovery(
                    fitted_cut_drop=_cut_drop,
                    bag_spec={"cut_width": _cw, "cut_length": _cl},
                )
                if _recovery_dict["recoverable"] and _recovery_dict["corners_used"] <= _corners_avail:
                    _corners_avail -= _recovery_dict["corners_used"]
                    _recovered = True

            if _recovered:
                _bag_details_in[_bt] = {
                    **_bcut,
                    "orientation_used":             "corner_waste",
                    "mtr_required":                 0.0,
                    "mtr_consumed":                 0.0,
                    "waste":                        0.0,
                    "corner_recovered":             True,
                    "corner_recovery_type":         _recovery_dict["recovery_type"],
                    "corner_recovery_original_mtr": _orig_mtr_pc,
                }
                _bag_combo_out.append({
                    "item_type":            _bt,
                    "cloth_source":         "corner_waste",
                    "corner_recovery_type": _recovery_dict["recovery_type"],
                    "corners_used":         _recovery_dict["corners_used"],
                    "orientation":          "corner_waste",
                    "width":                None,
                    "mtr_per_set":          0.0,
                    "waste_per_set":        0.0,
                    "efficiency":           None,
                    "repeats":              None,
                })
                _bag_log.append((_bt, "corner_waste", _cw, _cl, _recovery_dict, _orig_mtr_pc * _cc))

            else:
                # Fresh cloth fallback — best efficiency across user_widths
                _best_f: tuple | None = None
                for _ori in ("L/L", "W/L"):
                    for _fw in user_widths:
                        try:
                            _res = compute_cut_plan(
                                item_type=_bt, size=size,
                                ready_width=_bcfg["ready_width"],
                                ready_length=_bcfg["ready_length"],
                                ready_drop=None,
                                shrinkage=_bcfg["shrinkage"],
                                margins=_bcfg["margins"],
                                fabric_width=_fw,
                                greige_factor=greige_factor,
                                cutting_pattern=_ori,
                                log_detail=False,
                            )
                            if _best_f is None or _res["marker_efficiency"] > _best_f[2]:
                                _best_f = (_ori, _fw, _res["marker_efficiency"], _res)
                        except ValueError:
                            pass

                if _best_f is None:
                    continue
                _ori, _fw, _eff, _res = _best_f
                _mtr_set = _res["mtr_required"] * _cc
                _fresh_mtr_ttl += _mtr_set
                _bag_details_in[_bt] = {**_res, "orientation_used": _ori, "corner_recovered": False}
                _bag_combo_out.append({
                    "item_type":    _bt,
                    "cloth_source": "fresh_cloth",
                    "orientation":  _ori,
                    "width":        _fw,
                    "mtr_per_set":  _mtr_set,
                    "waste_per_set": _res["waste"] * _cc,
                    "efficiency":   _eff,
                    "repeats":      _res["repeats"],
                })
                _bag_log.append((_bt, "fresh_cloth", _cw, _cl, None, 0.0))
                _reason = (
                    f"cut {_cw:.1f}\"x{_cl:.1f}\" does not fit in fitted corner "
                    f"(cut_drop={_cut_drop:.1f}\")" if _cut_drop
                    else "no fitted sheet"
                )
                warnings_list.append(
                    f"[BAG_FRESH_CLOTH] {_bt}: {_reason}. "
                    f"Using fresh cloth: {_ori} on {_fw:.0f}\", mtr/set={_mtr_set:.4f} m."
                )

        # Log section
        _corners_used  = _corners_total - _corners_avail
        _any_recovered = any(src == "corner_waste" for _, src, *_ in _bag_log)
        if _dbg and _bag_log:
            LOG.debug("")
            LOG.debug(SEP)
            LOG.debug("CORNER RECOVERY — Step 14")
            if _cut_drop:
                LOG.debug("  fitted cut_drop = %s\"  ->  %d x (%s\"x%s\") corners",
                          _fmt(_cut_drop), _corners_total, _fmt(_cut_drop), _fmt(_cut_drop))
            LOG.debug(SEP)
            for _bt2, _src2, _cw2, _cl2, _rec2, _om2 in _bag_log:
                if _src2 == "corner_waste":
                    _rtype2 = _rec2["recovery_type"]
                    _ddims  = (f"{2*_cut_drop:.0f}\"x{_cut_drop:.1f}\""
                               if _rtype2 == "paired" else f"{_cut_drop:.1f}\"x{_cut_drop:.1f}\"")
                    LOG.debug("  %s  cut=%s\"x%s\"  ->  %s (%s)  [%d corner(s)]  ZEROED",
                              _bt2, _fmt(_cw2), _fmt(_cl2),
                              _rtype2, _ddims, _rec2["corners_used"])
                else:
                    LOG.debug("  %s  cut=%s\"x%s\"  ->  fresh cloth (no corner fit)",
                              _bt2, _fmt(_cw2), _fmt(_cl2))
            LOG.debug("  Corners: %d/%d used", _corners_used, _corners_total)
            LOG.debug(SEP)

        # Warning for recovered bags
        if _any_recovered and _cut_drop:
            _wlines = [
                f"[CORNER_RECOVERY] fitted drop={_cut_drop:.1f}\": "
                f"{_corners_used}/{_corners_total} corners used."
            ]
            for _bt2, _src2, _cw2, _cl2, _rec2, _om2 in _bag_log:
                if _src2 == "corner_waste":
                    _wlines.append(
                        f"  {_bt2} {_cw2:.1f}\" x {_cl2:.1f}\" "
                        f"-> {_rec2['recovery_type']} ({_rec2['corners_used']} corner(s)), "
                        f"saved {_om2:.4f} m"
                    )
            _ttl_saved = sum(_om for _, _s, *_, _om in _bag_log if _s == "corner_waste")
            _wlines.append(f"  Total saved: {_ttl_saved:.4f} m")
            warnings_list.append("\n".join(_wlines))

        # Convert to output units then merge into all output detail dicts
        for _bt2, _det in _bag_details_in.items():
            _det_out = _convert_result_dims_out(_det) if units == "cm" else _det
            rec_details_out[_bt2]     = _det_out
            legacy_item_details[_bt2] = _det_out
            user_item_details[_bt2]   = _det_out
            if not share_search:
                opt_item_details[_bt2] = _det_out

        # Convert combo entry widths then append to rec_result_out
        if units == "cm":
            for _e in _bag_combo_out:
                if _e.get("width") is not None:
                    _e["width"] = _convert_dim_out(_e["width"], "cm")

        if rec_result_out is not None and _bag_combo_out:
            _existing_w = set(rec_result_out.get("widths_used", []))
            _fresh_w    = {_e["width"] for _e in _bag_combo_out
                           if _e.get("cloth_source") == "fresh_cloth" and _e.get("width") is not None}
            _new_widths = sorted(_existing_w | _fresh_w)
            rec_result_out = {
                **rec_result_out,
                "items":             list(rec_result_out.get("items", [])) + _bag_combo_out,
                "total_mtr_per_set": rec_result_out["total_mtr_per_set"] + _fresh_mtr_ttl,
                "widths_used":       _new_widths,
                "greige_sku_count":  len(_new_widths),
            }
            legacy_selected = _repack_legacy_scenario(rec_result_out)

    if _dbg:
        LOG.debug("")
        LOG.debug(BAR)
        LOG.debug("RESULT SUMMARY")
        LOG.debug("  ranked_results   : %d entries", len(ranked_out))
        if opt_best:
            LOG.debug("  optimal.best MTR : %s m  label=%s  SKUs=%d",
                      _fmt(opt_best["total_mtr_per_set"]),
                      opt_best["label"], opt_best["greige_sku_count"])
        if user_best and not share_search:
            LOG.debug("  user.best MTR    : %s m  label=%s  SKUs=%d",
                      _fmt(user_best["total_mtr_per_set"]),
                      user_best["label"], user_best["greige_sku_count"])
        LOG.debug("  recommendation   : source=%s  same_as_user=%s",
                  recommendation.get("source"), recommendation.get("same_as_user_request"))
        LOG.debug("  warnings         : %d", len(warnings_list))
        LOG.debug(SEP)

    # ── Log final suggested groupings table ───────────────────────────────
    if _dbg and ranked_out:
        _top_n = min(20, len(ranked_out))
        LOG.debug("")
        LOG.debug(BAR)
        LOG.debug("FINAL SUGGESTED GROUPINGS  (top %d of %d)", _top_n, len(ranked_out))
        LOG.debug("  %-4s  %-9s  %-10s  %-10s  %-8s  %-10s  %-4s  %s",
                  "Rk", "Source", "Label", "MTR/set", "AvgEff%", "Waste", "SKUs", "Avail")
        LOG.debug("  %-4s  %-9s  %-10s  %-10s  %-8s  %-10s  %-4s  %s",
                  "--", "------", "--------", "-------", "-------", "-----", "----", "-----")
        for r in ranked_out[:_top_n]:
            avail = "Yes" if r.get("all_widths_available") else "No"
            LOG.debug("  %-4d  %-9s  %-10s  %s m  %-8s  %s m  %-4d  %s",
                      r["rank"], r.get("source", "?"), r.get("label", "?"),
                      _fmt(r["total_mtr_per_set"]),
                      _pct(r["avg_marker_efficiency"]),
                      _fmt(r["total_waste_m"]),
                      r["greige_sku_count"], avail)
            combo_items = r.get("items", [])
            for idx, it in enumerate(combo_items):
                prefix = "└─" if idx == len(combo_items) - 1 else "├─"
                LOG.debug("       %s %-12s  %-3s  %6.1f\"  eff=%s  mtr/set=%s m",
                          prefix, it["item_type"], it["orientation"], it["width"],
                          _pct(it["efficiency"]), _fmt(it["mtr_per_set"]))
        LOG.debug(BAR)

    # ── Log full detail for recommendation combo (once, after search) ─────
    if _dbg and rec_combo_raw is not None:
        LOG.debug("")
        LOG.debug(SEP)
        LOG.debug("RECOMMENDATION — DETAILED CALCULATION")
        LOG.debug("  Replaying compute_cut_plan for each item in recommended combo")
        LOG.debug(SEP)
        for entry in rec_combo_raw["items"]:
            item_type = entry["item_type"]
            cfg = config_map.get(item_type)
            if cfg is None:
                continue
            try:
                compute_cut_plan(
                    item_type=item_type,
                    size=size,
                    ready_width=cfg["ready_width"],
                    ready_length=cfg["ready_length"],
                    ready_drop=cfg.get("ready_drop"),
                    shrinkage=cfg["shrinkage"],
                    margins=cfg["margins"],
                    fabric_width=entry["width"],
                    greige_factor=greige_factor,
                    cutting_pattern=entry["orientation"],
                    log_detail=True,
                )
            except ValueError as exc:
                LOG.debug("  [SKIP] %s: %s", item_type, exc)
        LOG.debug(SEP)

    return {
        # Core info
        "size": size,
        "order_qty": order_qty,
        "units": units,
        "warnings": warnings_list,

        # User-requested view
        "user_requested": {
            "orientations_requested": {
                it: config_map[it].get("user_orientation") for it in config_map
            },
            "all_combinations": user_combos_out,
            "best": user_best_out,
            "item_details": user_item_details,
        },

        # Globally optimal view
        "optimal": {
            "widths_searched": opt_widths_out,
            "all_combinations": opt_combos_out,
            "best": opt_best_out,
            "item_details": opt_item_details,
        },

        # Ranked results
        "ranked_results": ranked_out,

        # Recommendation
        "recommendation": {
            **recommendation,
            "result": rec_result_out,
            "item_details": rec_details_out,
        },

        # Legacy backwards-compat keys
        "selected_scenario": legacy_selected,
        "scenario_used": legacy_scenario_used,
        "all_scenarios": legacy_all_scen,
        "item_details": legacy_item_details,
        "fallback_applied": fallback_applied,
    }


# ═══════════════════════════════════════════════════════════════════════════
# HELPERS — VALIDATION & CONVERSION
# ═══════════════════════════════════════════════════════════════════════════

def _validate_inputs(size, fabric_type, units, items):
    if size not in _VALID_SIZES:
        raise ValueError(f"Unknown size: {size!r}. Valid: {_VALID_SIZES}")
    if fabric_type not in _VALID_FABRIC_TYPES:
        raise ValueError(f"fabric_type must be 'solid' or 'pattern', got {fabric_type!r}")
    if units not in _VALID_UNITS:
        raise ValueError(f"units must be 'inches' or 'cm', got {units!r}")
    if not items:
        raise ValueError("items dict must not be empty")


def _convert_dim(value: float, from_units: str) -> float:
    return value / CM_PER_INCH if from_units == "cm" else value


def _convert_dim_out(value: float, to_units: str) -> float:
    return value * CM_PER_INCH if to_units == "cm" else value


def _convert_items_to_inches(items: dict, units: str) -> dict:
    if units == "inches":
        return items
    result = {}
    for itype, spec in items.items():
        s = dict(spec)
        s["ready_width"]  = _convert_dim(spec["ready_width"], units)
        s["ready_length"] = _convert_dim(spec["ready_length"], units)
        if spec.get("ready_drop") is not None:
            s["ready_drop"] = _convert_dim(spec["ready_drop"], units)
        result[itype] = s
    return result


def _combine_shrinkage(greige: dict, ready: dict | None) -> dict:
    """Multiply Stage 1 × Stage 2 shrinkage. Stage 2 defaults to identity."""
    r = ready or {"width": 1.0, "length": 1.0}
    return {
        "width":  greige["width"]  * r["width"],
        "length": greige["length"] * r["length"],
    }


def _generate_widths(available_widths: list | None, units: str) -> list:
    """Return candidate widths in inches. Defaults to 100"–150" when None."""
    if available_widths is not None:
        if units == "cm":
            return [_convert_dim(w, "cm") for w in available_widths]
        return list(available_widths)
    return [float(w) for w in range(100, 151)]


def _extract_spec_params(item_dict: dict) -> dict:
    return {k: v for k, v in item_dict.items() if k in _SPEC_PARAMS and v is not None}


# ═══════════════════════════════════════════════════════════════════════════
# HELPERS — CHOICE ENUMERATION
# ═══════════════════════════════════════════════════════════════════════════

def _enumerate_item_choices(
    item_type: str, size: str, cfg: dict,
    greige_factor: float, widths: list
) -> list:
    """
    Return all valid (orientation, width) choices for one item.
    Calls find_optimal_fabric_width for both W/L and L/L, extracting every
    width where fits=True. Returns list of choice dicts.
    """
    choices = []
    for orientation in ("W/L", "L/L"):
        fw_res = find_optimal_fabric_width(
            item_type=item_type,
            size=size,
            ready_width=cfg["ready_width"],
            ready_length=cfg["ready_length"],
            ready_drop=cfg.get("ready_drop"),
            shrinkage=cfg["shrinkage"],
            margins=cfg["margins"],
            greige_factor=greige_factor,
            cutting_pattern=orientation,
            available_widths=widths,
        )
        for r in fw_res["all_results"]:
            if r["fits"] and r["result"] is not None:
                choices.append({
                    "orientation":     orientation,
                    "width":           r["width"],
                    "mtr_per_piece":   r["result"]["mtr_required"],
                    "efficiency":      r["efficiency"],
                    "waste_per_piece": r["result"]["waste"],
                    "repeats":         r["repeats"],
                })
    return choices


def _filter_choices_for_user(
    full_choices: dict, config_map: dict, warnings: list
) -> tuple:
    """
    Filter per-item choices to user's requested orientation.
    If user orientation fits no widths → ORIENTATION_FALLBACK warning + include all.
    Returns (user_choices_dict, fallback_applied).
    """
    user_choices = {}
    fallback_applied = False

    for item_type, choices in full_choices.items():
        user_ori = config_map[item_type].get("user_orientation")
        if user_ori is None:
            user_choices[item_type] = choices
            continue

        filtered = [c for c in choices if c["orientation"] == user_ori]
        if filtered:
            user_choices[item_type] = filtered
        else:
            alternate = "L/L" if user_ori == "W/L" else "W/L"
            warnings.append(
                f"[ORIENTATION_FALLBACK] {item_type}: orientation {user_ori!r} does not fit "
                f"at any available width. Including all orientations in user-requested view."
            )
            user_choices[item_type] = choices
            fallback_applied = True

    return user_choices, fallback_applied


# ═══════════════════════════════════════════════════════════════════════════
# HELPERS — EXHAUSTIVE SEARCH
# ═══════════════════════════════════════════════════════════════════════════

def _label_combo(sku_count: int, item_count: int) -> str:
    if sku_count == 1:
        return "grouped"
    if sku_count == item_count:
        return "per-item"
    return f"hybrid-{sku_count}"


_MAX_CHOICES_PER_ITEM = 30  # cap per item before cartesian product (30^N_items max combos)


def _exhaustive_search(per_item_choices: dict, component_counts: dict) -> list:
    """
    Generate every (orientation × width) combination across all items.
    Returns list sorted by total_mtr ASC → avg_efficiency DESC → total_waste ASC.

    Note: for N items with V valid choices each, this is O(V^N) combinations.
    Choices per item are capped to _MAX_CHOICES_PER_ITEM (sorted best-MTR first)
    to prevent combinatorial explosion when optimal_widths spans a wide range.
    """
    item_types = list(per_item_choices.keys())
    n_items = len(item_types)
    _MAX_TOTAL_COMBOS = 500_000
    max_per_item = max(6, min(_MAX_CHOICES_PER_ITEM, int(_MAX_TOTAL_COMBOS ** (1.0 / n_items))))
    choice_lists = []
    for it in item_types:
        ch = sorted(per_item_choices[it], key=lambda c: (c["mtr_per_piece"], -c["efficiency"]))
        if len(ch) > max_per_item:
            LOG.debug("  _exhaustive_search: %s capped %d → %d choices (best MTR, n_items=%d)",
                      it, len(ch), max_per_item, n_items)
            ch = ch[:max_per_item]
        choice_lists.append(ch)
    combos = []

    for combo in _iproduct(*choice_lists):
        total_mtr, total_waste, efficiencies = 0.0, 0.0, []
        items_out, widths_set = [], set()

        for item_type, choice in zip(item_types, combo):
            cc        = component_counts.get(item_type, 1)
            mtr_set   = choice["mtr_per_piece"]   * cc
            waste_set = choice["waste_per_piece"]  * cc
            total_mtr  += mtr_set
            total_waste += waste_set
            efficiencies.append(choice["efficiency"])
            widths_set.add(choice["width"])
            items_out.append({
                "item_type":   item_type,
                "orientation": choice["orientation"],
                "width":       choice["width"],
                "mtr_per_set": mtr_set,
                "efficiency":  choice["efficiency"],
                "waste_per_set": waste_set,
                "repeats":     choice["repeats"],
            })

        avg_eff     = sum(efficiencies) / len(efficiencies)
        widths_used = sorted(widths_set)
        sku_count   = len(widths_used)

        combos.append({
            "items":              items_out,
            "total_mtr_per_set":  total_mtr,
            "avg_marker_efficiency": avg_eff,
            "total_waste_m":      total_waste,
            "greige_sku_count":   sku_count,
            "widths_used":        widths_used,
            "label":              _label_combo(sku_count, len(item_types)),
        })

    # Rank: total_mtr ASC → avg_eff DESC → waste ASC
    combos.sort(key=lambda r: (
        r["total_mtr_per_set"],
        -r["avg_marker_efficiency"],
        r["total_waste_m"],
    ))
    return combos


def _make_combo_key(combo: dict) -> tuple:
    """Hashable key based on item→(orientation, width) assignments."""
    return tuple(sorted(
        (it["item_type"], it["orientation"], it["width"])
        for it in combo["items"]
    ))


# ═══════════════════════════════════════════════════════════════════════════
# HELPERS — ITEM DETAILS
# ═══════════════════════════════════════════════════════════════════════════

def _compute_item_details_from_combo(
    size: str, combo: dict | None, config_map: dict, greige_factor: float
) -> dict:
    """Call compute_cut_plan for each item at its combo-assigned (orientation, width)."""
    if combo is None:
        return {}
    details = {}
    for entry in combo["items"]:
        item_type = entry["item_type"]
        cfg = config_map.get(item_type)
        if cfg is None:
            continue
        try:
            result = compute_cut_plan(
                item_type=item_type,
                size=size,
                ready_width=cfg["ready_width"],
                ready_length=cfg["ready_length"],
                ready_drop=cfg.get("ready_drop"),
                shrinkage=cfg["shrinkage"],
                margins=cfg["margins"],
                fabric_width=entry["width"],
                greige_factor=greige_factor,
                cutting_pattern=entry["orientation"],
                log_detail=False,
            )
            result["orientation_used"] = entry["orientation"]
            details[item_type] = result
        except ValueError:
            pass
    return details


# ═══════════════════════════════════════════════════════════════════════════
# HELPERS — RANKING & RECOMMENDATION
# ═══════════════════════════════════════════════════════════════════════════

def _float_eq(a: float, b: float) -> bool:
    """Float equality using relative tolerance."""
    return math.isclose(a, b, rel_tol=_FLOAT_RTOL)


def _build_ranked_results(
    user_combos: list, opt_combos: list,
    user_widths_set: set, limit: int | None
) -> list:
    """
    Merge combos from both views, deduplicate, sort, and annotate.
    Combos appearing in both views are marked source="both".
    """
    seen: dict = {}   # combo_key → result dict

    for combo in user_combos:
        key = _make_combo_key(combo)
        if key not in seen:
            seen[key] = {
                **combo,
                "source": "user_requested",
                "all_widths_available": all(
                    w in user_widths_set for w in combo["widths_used"]
                ),
            }

    for combo in opt_combos:
        key = _make_combo_key(combo)
        if key in seen:
            seen[key]["source"] = "both"
        else:
            seen[key] = {
                **combo,
                "source": "optimal",
                "all_widths_available": all(
                    w in user_widths_set for w in combo["widths_used"]
                ),
            }

    # Sort: total_mtr ASC → avg_eff DESC → waste ASC
    # Tiebreaker: user_requested / both before optimal-only
    _source_rank = {"user_requested": 0, "both": 0, "optimal": 1}
    all_results = sorted(
        seen.values(),
        key=lambda r: (
            r["total_mtr_per_set"],
            -r["avg_marker_efficiency"],
            r["total_waste_m"],
            _source_rank.get(r["source"], 1),
        ),
    )

    if limit is not None:
        all_results = all_results[:limit]

    for i, r in enumerate(all_results, start=1):
        r["rank"] = i

    return all_results


def _build_recommendation(
    ranked: list, user_best: dict | None, opt_best: dict,
    scenario_override: str | None, order_qty: int,
    fallback_applied: bool = False,
    override_a_no_grouped: bool = False,
) -> dict:
    """Pick the top-ranked result and compute deltas vs user-requested best."""
    top = ranked[0] if ranked else None

    if user_best is None:
        same = False
        mtr_delta = 0.0
        eff_delta = 0.0
    else:
        values_match = (
            _float_eq(user_best["total_mtr_per_set"],        opt_best["total_mtr_per_set"]) and
            _float_eq(user_best["avg_marker_efficiency"], opt_best["avg_marker_efficiency"])
        )
        # Fallback means the user's actual orientation was never honored — never "same"
        same = values_match and not fallback_applied
        mtr_delta = opt_best["total_mtr_per_set"]       - user_best["total_mtr_per_set"]
        eff_delta = opt_best["avg_marker_efficiency"]   - user_best["avg_marker_efficiency"]

    if scenario_override == "A" and override_a_no_grouped:
        reason = (
            "scenario_override='A' requested grouped (1 SKU) but no single-width combination "
            "fits all items; showing best available result instead"
        )
    elif scenario_override == "A":
        reason = "Grouped (1 SKU) forced by scenario_override='A'"
    elif fallback_applied:
        reason = (
            "Requested orientation(s) did not fit any available width — "
            "fallback orientation used; result shown is best available, not user-requested"
        )
    elif same:
        reason = "User-requested configuration is already globally optimal"
    elif top is None:
        reason = "No valid combination found"
    else:
        sku_note = ""
        if order_qty < 1000 and top.get("greige_sku_count", 1) > 1:
            sku_note = f"; note: low order qty ({order_qty}) may prefer grouped (1 SKU)"
        reason = (
            f"Optimal gives {eff_delta*100:+.2f}% avg efficiency and "
            f"{mtr_delta:+.4f} m MTR vs user request "
            f"({top.get('label','?')}, {top.get('greige_sku_count','?')} SKU(s)){sku_note}"
        )

    return {
        "source":                          top["source"] if top else "optimal",
        "same_as_user_request":            same,
        "result":                          top,        # overwritten with converted dims in plan_cut
        "item_details":                    {},         # populated in plan_cut
        "reason":                          reason,
        "mtr_delta_vs_user_request":       mtr_delta,
        "efficiency_delta_vs_user_request": eff_delta,
    }


def _emit_orientation_delta_warnings(
    user_best: dict | None, opt_best: dict | None,
    config_map: dict, warnings: list
):
    """Emit [ORIENTATION_DELTA] when user and optimal pick different orientations for an item."""
    if user_best is None or opt_best is None:
        return
    user_map = {it["item_type"]: it for it in user_best.get("items", [])}
    opt_map  = {it["item_type"]: it for it in opt_best.get("items",  [])}

    for item_type in config_map:
        u_entry = user_map.get(item_type)
        o_entry = opt_map.get(item_type)
        if u_entry is None or o_entry is None:
            continue
        if u_entry["orientation"] != o_entry["orientation"]:
            u_eff = u_entry["efficiency"]
            o_eff = o_entry["efficiency"]
            gap = (o_eff - u_eff) * 100
            if abs(gap) >= 1.0:
                warnings.append(
                    f"[ORIENTATION_DELTA] {item_type}: user {u_entry['orientation']} "
                    f"eff={u_eff*100:.1f}% vs optimal {o_entry['orientation']} "
                    f"eff={o_eff*100:.1f}% ({gap:+.1f}%) — consider optimal"
                )


# ═══════════════════════════════════════════════════════════════════════════
# HELPERS — LEGACY BACKWARDS-COMPAT OUTPUT  (corner recovery is now inline)
# ═══════════════════════════════════════════════════════════════════════════

def _apply_corner_recovery(  # DEPRECATED — kept only to avoid hard break if called externally
    rec_details: dict,
    legacy_item_details: dict,
    warnings_list: list,
    _dbg: bool,
) -> tuple:
    """
    Check whether bag panels (bag_part / bag_front / bag_back) fit in the fitted
    sheet corner cutouts. Corner budget = 4 corners (each cut_drop × cut_drop).
    Panels are processed largest-area-first; each recoverable panel consumes 1 or 2
    corners. If budget allows, MTR is zeroed for that panel.

    Returns (rec_details_new, legacy_item_details_new, recovery_info, warnings_list).
    recovery_info is a list of per-panel results (or None if nothing to recover).
    """
    fitted = rec_details.get("fitted")
    if fitted is None:
        return rec_details, legacy_item_details, None, warnings_list

    cut_drop = fitted.get("cut_drop")
    if cut_drop is None or cut_drop <= 0:
        return rec_details, legacy_item_details, None, warnings_list

    bag_keys = [k for k in rec_details if k in _BAG_ITEM_TYPES]
    if not bag_keys:
        return rec_details, legacy_item_details, None, warnings_list

    # Sort bag panels largest-area-first so the panel that needs 2 corners (paired)
    # gets first pick of the budget before smaller panels.
    bag_keys_sorted = sorted(
        bag_keys,
        key=lambda k: rec_details[k]["cut_width"] * rec_details[k]["cut_length"],
        reverse=True,
    )

    # Deep-copy so we don't mutate the originals
    rec_details_new         = copy.deepcopy(rec_details)
    legacy_item_details_new = copy.deepcopy(legacy_item_details)

    corners_available = 4       # 4 corners per fitted sheet
    corners_total     = 4
    total_mtr_saved   = 0.0
    recovery_log      = []      # (bag_type, recovery_result, original_mtr, zeroed)

    for bag_type in bag_keys_sorted:
        bag      = rec_details[bag_type]
        bag_spec = {"cut_width": bag["cut_width"], "cut_length": bag["cut_length"]}
        recovery = analyze_corner_recovery(fitted_cut_drop=cut_drop, bag_spec=bag_spec)

        if recovery["recoverable"] and recovery["corners_used"] <= corners_available:
            corners_available -= recovery["corners_used"]
            original_mtr = rec_details_new[bag_type].get("mtr_required", 0.0)
            for field in ("mtr_required", "mtr_consumed", "waste"):
                if field in rec_details_new[bag_type]:
                    rec_details_new[bag_type][field] = 0.0
            rec_details_new[bag_type]["corner_recovered"]              = True
            rec_details_new[bag_type]["corner_recovery_type"]          = recovery["recovery_type"]
            rec_details_new[bag_type]["corner_recovery_original_mtr"]  = original_mtr
            if bag_type in legacy_item_details_new:
                for field in ("mtr_required", "mtr_consumed", "waste"):
                    if field in legacy_item_details_new[bag_type]:
                        legacy_item_details_new[bag_type][field] = 0.0
                legacy_item_details_new[bag_type]["corner_recovered"]             = True
                legacy_item_details_new[bag_type]["corner_recovery_type"]         = recovery["recovery_type"]
                legacy_item_details_new[bag_type]["corner_recovery_original_mtr"] = original_mtr
            total_mtr_saved += original_mtr
            recovery_log.append((bag_type, recovery, original_mtr, True))
        else:
            recovery_log.append((bag_type, recovery, 0.0, False))

    corners_used = corners_total - corners_available
    any_recovered = any(zeroed for _, _, _, zeroed in recovery_log)

    if not any_recovered:
        # Nothing was recoverable — return originals unchanged
        return rec_details, legacy_item_details, recovery_log, warnings_list

    # ── Emit dedicated log section ────────────────────────────────────────────
    if _dbg:
        LOG.debug("")
        LOG.debug(SEP)
        LOG.debug("CORNER RECOVERY APPLIED (Step 14)")
        LOG.debug("  fitted cut_drop = %s\"  →  %d × (%s\"×%s\") corners",
                  _fmt(cut_drop), corners_total, _fmt(cut_drop), _fmt(cut_drop))
        LOG.debug(SEP)
        for bag_type, recovery, original_mtr, zeroed in recovery_log:
            bag = rec_details[bag_type]
            LOG.debug("  %s  %s\"×%s\":", bag_type,
                      _fmt(bag["cut_width"]), _fmt(bag["cut_length"]))
            if zeroed:
                rtype = recovery["recovery_type"]
                cu    = recovery["corners_used"]
                pair_long = 2 * cut_drop
                if rtype == "paired":
                    dims = f"{pair_long:.0f}\"×{cut_drop:.1f}\""
                else:
                    dims = f"{cut_drop:.1f}\"×{cut_drop:.1f}\""
                corners_after = corners_total - sum(
                    r["corners_used"] for _, r, _, z in recovery_log
                    if z and recovery_log.index((bag_type, recovery, original_mtr, zeroed)) >=
                       recovery_log.index(next(x for x in recovery_log if x[0] == bag_type))
                )
                LOG.debug("    %s (%s) %s  [%d corner(s) used]",
                          rtype, dims, TICK, cu)
                LOG.debug("    %s m → 0.0000 m  (ZEROED)", _fmt(original_mtr))
            else:
                LOG.debug("    NOT recoverable — %s", recovery.get("flag", "no fit"))
        LOG.debug("  " + "─" * 50)
        LOG.debug("  Corners: %d/%d used  |  Saved: %s m total",
                  corners_used, corners_total, _fmt(total_mtr_saved))
        LOG.debug("  ↑ Supersedes the 2A fresh-cloth calculations above")
        LOG.debug(SEP)

    # ── Build combined warning ────────────────────────────────────────────────
    warnings_list = list(warnings_list)
    lines = [
        f"[CORNER_RECOVERY] fitted drop={cut_drop:.1f}\": {corners_used}/{corners_total} corners used."
    ]
    for bag_type, recovery, original_mtr, zeroed in recovery_log:
        if zeroed:
            bag = rec_details[bag_type]
            lines.append(
                f"  {bag_type} {bag['cut_width']:.1f}\" x {bag['cut_length']:.1f}\" "
                f"-> {recovery['recovery_type']} ({recovery['corners_used']} corner(s)), "
                f"saved {original_mtr:.4f} m"
            )
    lines.append(f"  Total saved: {total_mtr_saved:.4f} m")
    warnings_list.append("\n".join(lines))

    return rec_details_new, legacy_item_details_new, recovery_log, warnings_list


# ═══════════════════════════════════════════════════════════════════════════
# HELPERS — LEGACY BACKWARDS-COMPAT OUTPUT
# ═══════════════════════════════════════════════════════════════════════════

def _repack_legacy_scenario(combo: dict | None) -> dict | None:
    """Convert a combo dict to the old selected_scenario shape."""
    if combo is None:
        return None
    return {
        "description": combo.get("label", ""),
        "items": [
            {
                "item_type":      it["item_type"],
                "width":          it["width"],
                "efficiency":     it["efficiency"],
                "mtr_per_set":    it["mtr_per_set"],
                "cutting_pattern": it["orientation"],
            }
            for it in combo.get("items", [])
        ],
        "total_mtr_per_set": combo.get("total_mtr_per_set"),
        "greige_sku_count":  combo.get("greige_sku_count"),
        "widths_used":       combo.get("widths_used", []),
    }


def _build_legacy_all_scenarios(opt_combos: list) -> dict:
    """Build legacy scenario_A/B/C from the best matching optimal combos."""
    if not opt_combos:
        return {"scenario_A": None, "scenario_B": None, "scenario_C": None}

    n_items = len(opt_combos[0]["items"])

    def _find(predicate):
        for c in opt_combos:
            if predicate(c):
                return _repack_legacy_scenario(c)
        return None

    return {
        "scenario_A": _find(lambda c: c["greige_sku_count"] == 1),
        "scenario_B": _find(lambda c: c["greige_sku_count"] == n_items),
        "scenario_C": _find(lambda c: 1 < c["greige_sku_count"] < n_items),
    }


def _combo_label_to_abc(combo: dict | None, n_items: int) -> str:
    """Map combo sku_count to legacy A/B/C letter for scenario_used field."""
    if combo is None:
        return "unknown"
    sku = combo.get("greige_sku_count", 0)
    if sku == 1:
        return "A"
    if sku >= n_items:
        return "B"
    return "C"


# ═══════════════════════════════════════════════════════════════════════════
# HELPERS — OUTPUT UNIT CONVERSION
# ═══════════════════════════════════════════════════════════════════════════

_DIM_FIELDS = frozenset({
    "bw_width", "bw_length", "bw_drop",
    "cut_width", "cut_length", "cut_drop",
    "greige_width", "fabric_width",
})


def _convert_result_dims_out(result: dict) -> dict:
    """Convert dimension fields in a compute_cut_plan result to cm. MTR values unchanged."""
    out = dict(result)
    for field in _DIM_FIELDS:
        if out.get(field) is not None:
            out[field] = _convert_dim_out(out[field], "cm")
    return out


def _convert_combo_dims_out(combo: dict) -> dict:
    """Convert width fields in a combo dict to cm."""
    if combo is None:
        return None
    out = dict(combo)
    out["widths_used"] = [_convert_dim_out(w, "cm") for w in combo["widths_used"]]
    out["items"] = [
        {**it, "width": _convert_dim_out(it["width"], "cm")}
        for it in combo["items"]
    ]
    return out


def _convert_ranked_entry_dims_out(entry: dict) -> dict:
    """Convert a ranked_results entry (combo + rank/source/available keys) to cm."""
    out = _convert_combo_dims_out(entry)
    # Preserve non-combo keys that don't need conversion
    for key in ("rank", "source", "all_widths_available"):
        if key in entry:
            out[key] = entry[key]
    return out
