"""
Rule Book — loads manufacturing rules and resolves margins for a given item/size/spec.

The rule book is the single source of truth for all manufacturing constants.
Neither the Math Engine nor the Optimization Engine hardcodes any margin value.
"""

import json
from pathlib import Path

DEFAULT_RULE_BOOK_PATH = Path(__file__).resolve().parent.parent.parent / "data" / "rule_book.json"


def load_rule_book(path: str | Path | None = None) -> dict:
    """Load the rule book JSON file and return as a dict."""
    path = Path(path) if path else DEFAULT_RULE_BOOK_PATH
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def resolve_margins(
    item_type: str,
    size: str | None = None,
    rule_book: dict | None = None,
    rule_book_path: str | Path | None = None,
    **spec_params,
) -> dict:
    """
    Resolve the margins dict for a given item type and size.

    This is the upstream function that looks up the rule book and produces
    the `margins` dict that gets passed to `compute_cut_plan()`.

    Parameters
    ----------
    item_type : str
        "flat" | "fitted" | "pillowcase" | "bag_part"
    size : str, optional
        "TWIN" | "FULL" | "QUEEN" | "KING" | "CAL_KING" | "SPC" | "KPC" etc.
    rule_book : dict, optional
        Pre-loaded rule book. If None, loads from rule_book_path or default.
    rule_book_path : str | Path, optional
        Path to rule book JSON.
    **spec_params : dict
        Additional spec parameters for rule matching:
        - hem_type: "pleat" | "simple"
        - construction: "L_SHAPE" | "U_SHAPE"
        - elastic_type: "simple" | "welfit" | "T-shape"

    Returns
    -------
    dict
        The margins dict matching the spec in CLAUDE.md Section 7.
    """
    if rule_book is None:
        rule_book = load_rule_book(rule_book_path)

    rules = rule_book.get("rules", [])
    best_match = None
    best_specificity = -1

    for rule in rules:
        applies = rule.get("applies_to", {})

        # Must match item type
        if applies.get("item") != item_type:
            continue

        specificity = 0
        matched = True

        # Check size constraint
        if "size" in applies:
            if size not in applies["size"]:
                continue
            specificity += 2  # size-specific rules are more specific

        # Check size exclusion
        if "size_exclude" in applies:
            if size in applies["size_exclude"]:
                continue
            specificity += 1

        # Check spec_params (hem_type, construction, elastic_type, etc.)
        for key, value in spec_params.items():
            if key in applies:
                rule_val = applies[key]
                if isinstance(rule_val, list):
                    if value not in rule_val:
                        matched = False
                        break
                else:
                    if value != rule_val:
                        matched = False
                        break
                specificity += 1

        if not matched:
            continue

        if specificity > best_specificity:
            best_specificity = specificity
            best_match = rule

    if best_match is None:
        raise ValueError(
            f"No rule found for item_type={item_type!r}, size={size!r}, "
            f"spec_params={spec_params}"
        )

    derives = best_match["derives"]

    # Build the margins dict according to the item type schema
    if item_type == "flat":
        return {
            "widthwise_margin": derives["widthwise_margin"],
            "lw_top": derives["lw_top"],
            "lw_bottom": derives["lw_bottom"],
        }
    elif item_type == "fitted":
        return {
            "tunnel_allowance": derives["tunnel_allowance"],
            "body_margin_w": derives["body_margin_w"],
            "body_margin_l": derives["body_margin_l"],
        }
    elif item_type == "pillowcase":
        return {
            "construction": derives["construction"],
            "widthwise_margin": derives["widthwise_margin"],
            "lw_top": derives["lw_top"],
            "lw_bottom": derives["lw_bottom"],
        }
    elif item_type in ("bag_part", "bag_front", "bag_back"):
        return {
            "hem_all_around": derives["hem_all_around"],
        }
    else:
        raise ValueError(f"Unknown item_type: {item_type!r}")
