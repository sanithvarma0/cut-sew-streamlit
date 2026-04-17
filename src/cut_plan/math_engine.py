"""
Math Engine (Component 1) — Deterministic, stateless cut plan computation.

Given validated inputs and an assigned fabric width, computes the complete
cut plan row for one item at one size. Same input = same output always.

All dimensions are in inches internally.
MTR conversion: inches / 39.37 = metres.
"""

import math
import logging

from .cut_logger import LOG, SEP, BAR, TICK, CROSS, _fmt, _pct

INCHES_PER_METRE = 39.37


def compute_cut_plan(
    item_type: str,
    size: str,
    ready_width: float,
    ready_length: float,
    ready_drop: float | None,
    shrinkage: dict | None,
    margins: dict,
    fabric_width: float,
    greige_factor: float,
    cutting_pattern: str,
    log_detail: bool = True,
) -> dict:
    """
    Compute the complete cut plan row for one item at one size.

    Parameters
    ----------
    item_type : str
        "flat" | "fitted" | "pillowcase" | "bag_part"
    size : str
        "TWIN" | "TWIN_XL" | "FULL" | "QUEEN" | "KING" | "CAL_KING" | "SPC" | "KPC"
    ready_width : float
        Ready (finished) width in inches.
    ready_length : float
        Ready (finished) length in inches.
    ready_drop : float | None
        Ready drop in inches (fitted sheet only).
    shrinkage : dict | None
        {"width": 0.95, "length": 0.97} or None.
        If None, BW = Ready (passthrough).
    margins : dict
        Pre-resolved from rule book. Structure depends on item_type.
    fabric_width : float
        Assigned fabric width in inches.
    greige_factor : float
        e.g. 0.95 — fabric_width / greige_factor = greige width.
    cutting_pattern : str
        "W/L" | "L/L"

    Returns
    -------
    dict with keys:
        bw_width, bw_length, bw_drop,
        cut_width, cut_length, cut_drop,
        greige_width, repeats,
        mtr_required, mtr_consumed, waste, marker_efficiency
    """
    _dbg = log_detail and LOG.isEnabledFor(logging.DEBUG)

    if _dbg:
        LOG.debug("")
        LOG.debug(SEP)
        LOG.debug("MATH ENGINE — compute_cut_plan")
        LOG.debug("  Size: %-10s  Item: %-12s  Pattern: %s", size, item_type.upper(), cutting_pattern)
        LOG.debug(SEP)
        LOG.debug("")
        LOG.debug("INPUTS")
        LOG.debug("  ready_width       = %s\"", _fmt(ready_width))
        LOG.debug("  ready_length      = %s\"", _fmt(ready_length))
        LOG.debug("  ready_drop        = %s", _fmt(ready_drop, '"') if ready_drop is not None else "n/a")
        LOG.debug("  fabric_width      = %s\"", _fmt(fabric_width))
        LOG.debug("  greige_factor     = %s", _fmt(greige_factor))
        LOG.debug("  cutting_pattern   = %s", cutting_pattern)
        if shrinkage is None:
            LOG.debug("  shrinkage         = None  (no shrinkage — BW = Ready)")
        else:
            LOG.debug("  shrinkage.width   = %s", _fmt(shrinkage["width"]))
            LOG.debug("  shrinkage.length  = %s", _fmt(shrinkage["length"]))
        LOG.debug("  margins           = %s", margins)

    # ── Step 1: Before-Wash dimensions ──────────────────────────────────
    bw_w, bw_l, bw_drop = _compute_before_wash(
        ready_width, ready_length, ready_drop, shrinkage, log_detail=log_detail
    )

    # ── Step 2: Cut dimensions (item-specific) ──────────────────────────
    if _dbg:
        LOG.debug("")
        LOG.debug(BAR)
        LOG.debug("STEP 2 — CUT DIMENSIONS  [%s]", item_type)

    if item_type == "flat":
        cut_w, cut_l, cut_drop = _cut_flat(bw_w, bw_l, margins, log_detail=log_detail)
    elif item_type == "fitted":
        cut_w, cut_l, cut_drop = _cut_fitted(bw_w, bw_l, bw_drop, margins, log_detail=log_detail)
    elif item_type == "pillowcase":
        cut_w, cut_l, cut_drop = _cut_pillowcase(bw_w, bw_l, margins, log_detail=log_detail)
    elif item_type in ("bag_part", "bag_front", "bag_back"):
        cut_w, cut_l, cut_drop = _cut_bag_part(bw_w, bw_l, margins, log_detail=log_detail)
    else:
        raise ValueError(f"Unknown item_type: {item_type!r}")

    # ── Step 3: Greige width ────────────────────────────────────────────
    greige_width = fabric_width / greige_factor

    if _dbg:
        LOG.debug("")
        LOG.debug(BAR)
        LOG.debug("STEP 3 — GREIGE WIDTH")
        LOG.debug("  greige_width = fabric_width / greige_factor")
        LOG.debug("               = %s / %s", _fmt(fabric_width), _fmt(greige_factor))
        LOG.debug("               = %s\"", _fmt(greige_width))

    # ── Step 4: Repeats, MTR, efficiency ────────────────────────────────
    repeats, mtr_req, mtr_cons, waste, marker_eff = _compute_layout(
        item_type, cut_w, cut_l, cut_drop, fabric_width, cutting_pattern, margins,
        log_detail=log_detail
    )

    if _dbg:
        LOG.debug("")
        LOG.debug(BAR)
        LOG.debug("RESULT  [%s %s]", size, item_type.upper())
        LOG.debug("  bw_width          = %s\"", _fmt(bw_w))
        LOG.debug("  bw_length         = %s\"", _fmt(bw_l))
        LOG.debug("  bw_drop           = %s", _fmt(bw_drop, '"') if bw_drop is not None else "n/a")
        LOG.debug("  cut_width         = %s\"", _fmt(cut_w))
        LOG.debug("  cut_length        = %s\"", _fmt(cut_l))
        LOG.debug("  cut_drop          = %s", _fmt(cut_drop, '"') if cut_drop is not None else "n/a")
        LOG.debug("  greige_width      = %s\"", _fmt(greige_width))
        LOG.debug("  repeats           = %d", repeats)
        LOG.debug("  mtr_required      = %s m", _fmt(mtr_req))
        LOG.debug("  mtr_consumed      = %s m", _fmt(mtr_cons))
        LOG.debug("  waste             = %s m", _fmt(waste))
        LOG.debug("  marker_efficiency = %s", _pct(marker_eff))
        LOG.debug(SEP)

    return {
        "item_type": item_type,
        "size": size,
        "cutting_pattern": cutting_pattern,
        "bw_width": bw_w,
        "bw_length": bw_l,
        "bw_drop": bw_drop,
        "cut_width": cut_w,
        "cut_length": cut_l,
        "cut_drop": cut_drop,
        "greige_width": greige_width,
        "fabric_width": fabric_width,
        "repeats": repeats,
        "mtr_required": mtr_req,
        "mtr_consumed": mtr_cons,
        "waste": waste,
        "marker_efficiency": marker_eff,
    }


# ═══════════════════════════════════════════════════════════════════════════
# INTERNAL HELPERS
# ═══════════════════════════════════════════════════════════════════════════


def _compute_before_wash(
    ready_w: float,
    ready_l: float,
    ready_drop: float | None,
    shrinkage: dict | None,
    log_detail: bool = True,
) -> tuple[float, float, float | None]:
    """Compute Before-Wash dimensions from Ready dimensions and shrinkage."""
    _dbg = log_detail and LOG.isEnabledFor(logging.DEBUG)

    if _dbg:
        LOG.debug("")
        LOG.debug(BAR)
        LOG.debug("STEP 1 — BEFORE-WASH DIMENSIONS")

    if shrinkage is None:
        if _dbg:
            LOG.debug("  shrinkage = None → BW = Ready (no adjustment)")
            LOG.debug("  BW_width  = %s\"", _fmt(ready_w))
            LOG.debug("  BW_length = %s\"", _fmt(ready_l))
            LOG.debug("  BW_drop   = %s", _fmt(ready_drop, '"') if ready_drop is not None else "n/a")
        return ready_w, ready_l, ready_drop

    shrink_w = shrinkage["width"]
    shrink_l = shrinkage["length"]

    bw_w = ready_w / shrink_w
    bw_l = ready_l / shrink_l

    bw_drop = None
    if ready_drop is not None:
        avg_shrink = (shrink_w + shrink_l) / 2.0
        bw_drop = ready_drop / avg_shrink
        if _dbg:
            LOG.debug("  drop_shrinkage = avg(shrink_w, shrink_l) = (%s + %s) / 2 = %s",
                      _fmt(shrink_w), _fmt(shrink_l), _fmt(avg_shrink))

    if _dbg:
        LOG.debug("  BW_width  = ready_width  / shrink_w = %s / %s = %s\"",
                  _fmt(ready_w), _fmt(shrink_w), _fmt(bw_w))
        LOG.debug("  BW_length = ready_length / shrink_l = %s / %s = %s\"",
                  _fmt(ready_l), _fmt(shrink_l), _fmt(bw_l))
        if bw_drop is not None:
            LOG.debug("  BW_drop   = ready_drop  / avg_shrink = %s / %s = %s\"",
                      _fmt(ready_drop), _fmt(avg_shrink), _fmt(bw_drop))
        else:
            LOG.debug("  BW_drop   = n/a")

    return bw_w, bw_l, bw_drop


def _cut_flat(bw_w: float, bw_l: float, margins: dict, log_detail: bool = True) -> tuple[float, float, None]:
    """
    Flat sheet cut dimensions.
      cut_w = BW_W + widthwise_margin
      cut_l = BW_L + lw_top + lw_bottom
    """
    wm  = margins["widthwise_margin"]
    top = margins["lw_top"]
    bot = margins["lw_bottom"]

    cut_w = bw_w + wm
    cut_l = bw_l + top + bot

    if log_detail and LOG.isEnabledFor(logging.DEBUG):
        LOG.debug("  cut_width  = BW_width + widthwise_margin")
        LOG.debug("             = %s + %s = %s\"", _fmt(bw_w), _fmt(wm), _fmt(cut_w))
        LOG.debug("  cut_length = BW_length + lw_top + lw_bottom")
        LOG.debug("             = %s + %s + %s = %s\"", _fmt(bw_l), _fmt(top), _fmt(bot), _fmt(cut_l))
        LOG.debug("  cut_drop   = n/a")

    return cut_w, cut_l, None


def _cut_fitted(
    bw_w: float, bw_l: float, bw_drop: float | None, margins: dict, log_detail: bool = True
) -> tuple[float, float, float]:
    """
    Fitted sheet cut dimensions.
      cut_drop = BW_drop + tunnel_allowance
      cut_w = BW_W + 2*cut_drop + body_margin_w
      cut_l = BW_L + 2*cut_drop + body_margin_l
    """
    if bw_drop is None:
        raise ValueError("Fitted sheet requires a drop value (ready_drop must not be None)")

    tunnel = margins["tunnel_allowance"]
    body_w = margins["body_margin_w"]
    body_l = margins["body_margin_l"]

    cut_drop = bw_drop + tunnel
    cut_w = bw_w + 2 * cut_drop + body_w
    cut_l = bw_l + 2 * cut_drop + body_l

    if log_detail and LOG.isEnabledFor(logging.DEBUG):
        LOG.debug("  cut_drop   = BW_drop + tunnel_allowance")
        LOG.debug("             = %s + %s = %s\"", _fmt(bw_drop), _fmt(tunnel), _fmt(cut_drop))
        LOG.debug("  cut_width  = BW_width + 2×cut_drop + body_margin_w")
        LOG.debug("             = %s + 2×%s + %s = %s\"",
                  _fmt(bw_w), _fmt(cut_drop), _fmt(body_w), _fmt(cut_w))
        LOG.debug("  cut_length = BW_length + 2×cut_drop + body_margin_l")
        LOG.debug("             = %s + 2×%s + %s = %s\"",
                  _fmt(bw_l), _fmt(cut_drop), _fmt(body_l), _fmt(cut_l))

    return cut_w, cut_l, cut_drop


def _cut_pillowcase(
    bw_w: float, bw_l: float, margins: dict, log_detail: bool = True
) -> tuple[float, float, None]:
    """
    Pillowcase cut dimensions — handles both U-shape and L-shape.

    U-SHAPE:
      cut_w = BW_W + widthwise_margin
      cut_l = 2*BW_L + lw_top + lw_bottom    (doubled length: front+back end-to-end)

    L-SHAPE:
      cut_w = 2*BW_W + widthwise_margin       (doubled width: front+back side-by-side)
      cut_l = BW_L + lw_top + lw_bottom
    """
    construction = margins["construction"]
    wm  = margins["widthwise_margin"]
    top = margins["lw_top"]
    bot = margins["lw_bottom"]

    if construction == "U_SHAPE":
        cut_w = bw_w + wm
        cut_l = 2 * bw_l + top + bot
        if log_detail and LOG.isEnabledFor(logging.DEBUG):
            LOG.debug("  construction = U_SHAPE  (length doubled: front+back end-to-end)")
            LOG.debug("  cut_width  = BW_width + widthwise_margin")
            LOG.debug("             = %s + %s = %s\"", _fmt(bw_w), _fmt(wm), _fmt(cut_w))
            LOG.debug("  cut_length = 2×BW_length + lw_top + lw_bottom")
            LOG.debug("             = 2×%s + %s + %s = %s\"", _fmt(bw_l), _fmt(top), _fmt(bot), _fmt(cut_l))
    elif construction == "L_SHAPE":
        cut_w = 2 * bw_w + wm
        cut_l = bw_l + top + bot
        if log_detail and LOG.isEnabledFor(logging.DEBUG):
            LOG.debug("  construction = L_SHAPE  (width doubled: front+back side-by-side)")
            LOG.debug("  cut_width  = 2×BW_width + widthwise_margin")
            LOG.debug("             = 2×%s + %s = %s\"", _fmt(bw_w), _fmt(wm), _fmt(cut_w))
            LOG.debug("  cut_length = BW_length + lw_top + lw_bottom")
            LOG.debug("             = %s + %s + %s = %s\"", _fmt(bw_l), _fmt(top), _fmt(bot), _fmt(cut_l))
    else:
        raise ValueError(f"Unknown pillowcase construction: {construction!r}")

    if log_detail and LOG.isEnabledFor(logging.DEBUG):
        LOG.debug("  cut_drop   = n/a")

    return cut_w, cut_l, None


def _cut_bag_part(
    bw_w: float, bw_l: float, margins: dict, log_detail: bool = True
) -> tuple[float, float, None]:
    """
    Bag part cut dimensions — simple rectangle.
      cut_w = BW_W + 2 * hem_all_around
      cut_l = BW_L + 2 * hem_all_around
    """
    hem = margins["hem_all_around"]
    cut_w = bw_w + 2 * hem
    cut_l = bw_l + 2 * hem

    if log_detail and LOG.isEnabledFor(logging.DEBUG):
        LOG.debug("  cut_width  = BW_width  + 2×hem_all_around = %s + 2×%s = %s\"",
                  _fmt(bw_w), _fmt(hem), _fmt(cut_w))
        LOG.debug("  cut_length = BW_length + 2×hem_all_around = %s + 2×%s = %s\"",
                  _fmt(bw_l), _fmt(hem), _fmt(cut_l))
        LOG.debug("  cut_drop   = n/a")

    return cut_w, cut_l, None


def _compute_layout(
    item_type: str,
    cut_w: float,
    cut_l: float,
    cut_drop: float | None,
    fabric_width: float,
    cutting_pattern: str,
    margins: dict,
    log_detail: bool = True,
) -> tuple[int, float, float, float, float]:
    """
    Compute repeats, MTR required, MTR consumed, waste, and marker efficiency.

    W/L (Width-of-piece along Length-of-roll):
      repeats = floor(fabric_width / cut_l)
      mtr_req = cut_w / 39.37 / repeats
      marker_eff = (repeats * cut_l) / fabric_width

    L/L (Length-of-piece along Length-of-roll):
      repeats = floor(fabric_width / cut_w)
      mtr_req = cut_l / 39.37 / repeats
      marker_eff = (repeats * cut_w) / fabric_width

    Fitted sheet (always W/L):
      marker_eff = (repeats * cut_w * cut_l - 4 * cut_drop^2) / (cut_w * fabric_width)
      — The 4*cut_drop² term accounts for the 4 corner cutouts.

    Returns: (repeats, mtr_required, mtr_consumed, waste, marker_efficiency)
    """
    _dbg = log_detail and LOG.isEnabledFor(logging.DEBUG)

    if _dbg:
        LOG.debug("")
        LOG.debug(BAR)
        LOG.debug("STEP 4 — LAYOUT  [%s pattern]", cutting_pattern)
        LOG.debug("  fabric_width = %s\"", _fmt(fabric_width))
        LOG.debug("  cut_width    = %s\"", _fmt(cut_w))
        LOG.debug("  cut_length   = %s\"", _fmt(cut_l))

    if cutting_pattern == "W/L":
        raw_repeats = fabric_width / cut_l
        repeats = math.floor(raw_repeats + 1e-9)
        if _dbg:
            LOG.debug("")
            LOG.debug("  repeats = floor(fabric_width / cut_length)")
            LOG.debug("          = floor(%s / %s)", _fmt(fabric_width), _fmt(cut_l))
            LOG.debug("          = floor(%s)", _fmt(raw_repeats))
            LOG.debug("          = %d", repeats)

        if repeats < 1:
            if _dbg:
                LOG.debug("  %s DOES NOT FIT: cut_length %s\" > fabric_width %s\"",
                          CROSS, _fmt(cut_l), _fmt(fabric_width))
            raise ValueError(
                f"Piece does not fit: cut_l={cut_l:.2f}\" > fabric_width={fabric_width:.2f}\""
            )
        if _dbg:
            LOG.debug("  %s Piece fits (repeats = %d ≥ 1)", TICK, repeats)

        mtr_req = cut_w / INCHES_PER_METRE / repeats

        if _dbg:
            LOG.debug("")
            LOG.debug("  mtr_required = cut_width / INCHES_PER_METRE / repeats")
            LOG.debug("               = %s / %s / %d", _fmt(cut_w), _fmt(INCHES_PER_METRE), repeats)
            LOG.debug("               = %s m", _fmt(mtr_req))

        if item_type == "fitted" and cut_drop is not None and cut_drop > 0:
            # Fitted sheet corner cutout correction — 4 corners wasted per piece × repeats pieces
            corner_area_per_piece = 4 * cut_drop ** 2
            useful_area = repeats * (cut_w * cut_l - corner_area_per_piece)
            total_area  = cut_w * fabric_width
            marker_eff  = useful_area / total_area
            if _dbg:
                LOG.debug("")
                LOG.debug("  FITTED CORNER CUTOUT CORRECTION (4 corners per piece × %d repeats)", repeats)
                LOG.debug("  corner_area/piece = 4 × cut_drop²  = 4 × %s² = 4 × %s = %s sq-in",
                          _fmt(cut_drop), _fmt(cut_drop ** 2), _fmt(corner_area_per_piece))
                LOG.debug("  marker_efficiency = repeats × (cut_w × cut_l − 4×cut_drop²) / (cut_w × fabric_width)")
                LOG.debug("                    = %d × (%s × %s − %s) / (%s × %s)",
                          repeats, _fmt(cut_w), _fmt(cut_l), _fmt(corner_area_per_piece),
                          _fmt(cut_w), _fmt(fabric_width))
                LOG.debug("                    = %d × (%s − %s) / %s",
                          repeats, _fmt(cut_w * cut_l), _fmt(corner_area_per_piece), _fmt(total_area))
                LOG.debug("                    = %s / %s", _fmt(useful_area), _fmt(total_area))
                LOG.debug("                    = %s  (%s)", _fmt(marker_eff), _pct(marker_eff))
        else:
            marker_eff = (repeats * cut_l) / fabric_width
            if _dbg:
                LOG.debug("")
                LOG.debug("  marker_efficiency = (repeats × cut_length) / fabric_width")
                LOG.debug("                    = (%d × %s) / %s", repeats, _fmt(cut_l), _fmt(fabric_width))
                LOG.debug("                    = %s / %s", _fmt(repeats * cut_l), _fmt(fabric_width))
                LOG.debug("                    = %s  (%s)", _fmt(marker_eff), _pct(marker_eff))

    elif cutting_pattern == "L/L":
        raw_repeats = fabric_width / cut_w
        repeats = math.floor(raw_repeats + 1e-9)
        if _dbg:
            LOG.debug("")
            LOG.debug("  repeats = floor(fabric_width / cut_width)")
            LOG.debug("          = floor(%s / %s)", _fmt(fabric_width), _fmt(cut_w))
            LOG.debug("          = floor(%s)", _fmt(raw_repeats))
            LOG.debug("          = %d", repeats)

        if repeats < 1:
            if _dbg:
                LOG.debug("  %s DOES NOT FIT: cut_width %s\" > fabric_width %s\"",
                          CROSS, _fmt(cut_w), _fmt(fabric_width))
            raise ValueError(
                f"Piece does not fit: cut_w={cut_w:.2f}\" > fabric_width={fabric_width:.2f}\""
            )
        if _dbg:
            LOG.debug("  %s Piece fits (repeats = %d ≥ 1)", TICK, repeats)

        mtr_req = cut_l / INCHES_PER_METRE / repeats

        if _dbg:
            LOG.debug("")
            LOG.debug("  mtr_required = cut_length / INCHES_PER_METRE / repeats")
            LOG.debug("               = %s / %s / %d", _fmt(cut_l), _fmt(INCHES_PER_METRE), repeats)
            LOG.debug("               = %s m", _fmt(mtr_req))

        if item_type == "fitted" and cut_drop is not None and cut_drop > 0:
            # Fitted sheet corner cutout correction — 4 corners wasted per piece × repeats pieces
            corner_area_per_piece = 4 * cut_drop ** 2
            useful_area = repeats * (cut_w * cut_l - corner_area_per_piece)
            total_area  = fabric_width * cut_l
            marker_eff  = useful_area / total_area
            if _dbg:
                LOG.debug("")
                LOG.debug("  FITTED CORNER CUTOUT CORRECTION (4 corners per piece × %d repeats)", repeats)
                LOG.debug("  corner_area/piece = 4 × cut_drop²  = 4 × %s² = 4 × %s = %s sq-in",
                          _fmt(cut_drop), _fmt(cut_drop ** 2), _fmt(corner_area_per_piece))
                LOG.debug("  marker_efficiency = repeats × (cut_w × cut_l − 4×cut_drop²) / (fabric_width × cut_l)")
                LOG.debug("                    = %d × (%s × %s − %s) / (%s × %s)",
                          repeats, _fmt(cut_w), _fmt(cut_l), _fmt(corner_area_per_piece),
                          _fmt(fabric_width), _fmt(cut_l))
                LOG.debug("                    = %d × (%s − %s) / %s",
                          repeats, _fmt(cut_w * cut_l), _fmt(corner_area_per_piece), _fmt(total_area))
                LOG.debug("                    = %s / %s", _fmt(useful_area), _fmt(total_area))
                LOG.debug("                    = %s  (%s)", _fmt(marker_eff), _pct(marker_eff))
        else:
            marker_eff = (repeats * cut_w) / fabric_width
            if _dbg:
                LOG.debug("")
                LOG.debug("  marker_efficiency = (repeats × cut_width) / fabric_width")
                LOG.debug("                    = (%d × %s) / %s", repeats, _fmt(cut_w), _fmt(fabric_width))
                LOG.debug("                    = %s / %s", _fmt(repeats * cut_w), _fmt(fabric_width))
                LOG.debug("                    = %s  (%s)", _fmt(marker_eff), _pct(marker_eff))

    else:
        raise ValueError(f"Unknown cutting_pattern: {cutting_pattern!r}")

    # Clamp: floor(raw + 1e-9) can rarely yield 1 extra repeat when the piece is just
    # over an exact boundary, pushing marker_eff marginally above 1.0 and waste negative.
    marker_eff = min(1.0, marker_eff)

    mtr_cons = mtr_req * marker_eff
    waste    = mtr_req - mtr_cons

    if _dbg:
        LOG.debug("")
        LOG.debug("  mtr_consumed = mtr_required × marker_efficiency")
        LOG.debug("               = %s × %s", _fmt(mtr_req), _fmt(marker_eff))
        LOG.debug("               = %s m", _fmt(mtr_cons))
        LOG.debug("  waste        = mtr_required − mtr_consumed")
        LOG.debug("               = %s − %s", _fmt(mtr_req), _fmt(mtr_cons))
        LOG.debug("               = %s m", _fmt(waste))

    return repeats, mtr_req, mtr_cons, waste, marker_eff
