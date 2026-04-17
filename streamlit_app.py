"""
Cut Planning System — Streamlit Web Application

Launch:
    uv run streamlit run streamlit_app.py
"""

import json
import re
import sys
from pathlib import Path

import pandas as pd
import streamlit as st

# ── Project path ──────────────────────────────────────────────────────────────
_ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(_ROOT))

from src.cut_plan import plan_cut, setup_logging
from src.cut_plan.rule_book import resolve_margins as _resolve_margins
from app.history import save_run, load_history, load_run

# ─────────────────────────────────────────────────────────────────────────────
# PAGE CONFIG  (must be first Streamlit call)
# ─────────────────────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="Cut Planner",
    page_icon="🧵",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ─────────────────────────────────────────────────────────────────────────────
# CONSTANTS
# ─────────────────────────────────────────────────────────────────────────────
VALID_SIZES   = ["TWIN", "TWIN_XL", "FULL", "QUEEN", "KING", "CAL_KING"]
ITEM_TYPES    = ["flat", "fitted", "pillowcase", "bag_front", "bag_back", "bag_part"]
BAG_TYPES     = {"bag_part", "bag_front", "bag_back"}
_ITEM_LABELS  = {
    "flat":       "Flat Sheet",
    "fitted":     "Fitted Sheet",
    "pillowcase": "Pillowcase",
    "bag_front":  "Bag Front",
    "bag_back":   "Bag Back",
    "bag_part":   "Bag Part",
}
TEST_SAMPLES_DIR = _ROOT / "test_samples"

# ─────────────────────────────────────────────────────────────────────────────
# CUSTOM CSS
# ─────────────────────────────────────────────────────────────────────────────
st.markdown("""
<style>
/* ── Section headers ── */
.section-hdr {
    font-size: 1rem; font-weight: 700; color: #1e293b;
    border-bottom: 2px solid #e2e8f0;
    padding-bottom: 4px; margin: 1.5rem 0 0.75rem 0;
    letter-spacing: 0.01em;
}

/* ── Recommendation card ── */
.rec-card {
    background: linear-gradient(135deg, #eff6ff 0%, #f0fdf4 100%);
    border-left: 5px solid #2563eb;
    padding: 1rem 1.25rem 0.75rem 1.25rem;
    border-radius: 0 10px 10px 0;
    margin-bottom: 0.75rem;
    box-shadow: 0 1px 4px rgba(0,0,0,0.06);
}
.rec-title { font-size: 1.1rem; font-weight: 700; color: #1e40af; margin: 0 0 6px 0; }
.rec-meta  { color: #475569; font-size: 0.875rem; line-height: 1.6; }
.rec-reason { color: #334155; font-size: 0.9rem; font-style: italic; margin-top: 4px; }

/* ── Comparison panel headers ── */
.cmp-hdr {
    background: #f1f5f9; border-radius: 8px 8px 0 0;
    padding: 0.45rem 0.9rem; font-weight: 600;
    color: #334155; text-align: center; font-size: 0.9rem;
    border: 1px solid #e2e8f0; border-bottom: none;
}
.cmp-hdr-opt { background: #eff6ff; color: #1d4ed8; }

/* ── Warning / note rows ── */
.warn-item {
    background: #fffbeb; border-left: 3px solid #f59e0b;
    padding: 0.45rem 0.8rem; margin: 0.2rem 0;
    border-radius: 0 6px 6px 0; font-size: 0.85rem;
    white-space: pre-wrap; word-break: break-word;
}
.note-item {
    background: #f8fafc; border-left: 3px solid #94a3b8;
    padding: 0.4rem 0.75rem; margin: 0.15rem 0;
    border-radius: 0 6px 6px 0; font-size: 0.85rem; color: #475569;
}

/* ── Sample badge ── */
.sample-badge {
    display: inline-block; background: #ede9fe; color: #6d28d9;
    padding: 1px 10px; border-radius: 12px; font-size: 0.78rem;
    font-weight: 500; margin-left: 8px; vertical-align: middle;
}

/* ── Run header ── */
.run-header {
    font-size: 1.25rem; font-weight: 700; color: #0f172a;
    margin-bottom: 0.25rem;
}
.run-sub { color: #64748b; font-size: 0.88rem; }

/* ── Sidebar run button ── */
div[data-testid="stSidebar"] button { text-align: left !important; }

/* ── Enhanced KPI metrics ── */
[data-testid="stMetricValue"] {
    font-size: 1.6rem !important; font-weight: 800 !important;
}
[data-testid="stMetricLabel"] {
    font-size: 0.78rem !important; text-transform: uppercase;
    letter-spacing: 0.06em; color: #64748b !important;
}

/* ── Active tab indicator ── */
[data-testid="stTabs"] button[aria-selected="true"] {
    border-bottom: 3px solid #2563eb !important; font-weight: 700;
}
[data-testid="stTabs"] button { font-size: 0.92rem; }

/* ── Sidebar polish ── */
[data-testid="stSidebar"] .stButton button {
    border-radius: 8px; font-size: 0.82rem;
}

/* ── Run entry card (sidebar) ── */
.run-entry {
    padding: 8px 12px; border-radius: 8px; border: 1px solid #e2e8f0;
    margin: 4px 0; font-size: 0.82rem; line-height: 1.45;
    transition: background 0.15s;
}
.run-entry:hover { background: #f1f5f9; }
.run-entry-label { font-weight: 600; color: #1e293b; }
.run-entry-meta  { color: #64748b; font-size: 0.75rem; }
.eff-dot {
    display: inline-block; width: 8px; height: 8px; border-radius: 50%;
    margin-right: 4px; vertical-align: middle;
}
.eff-green  { background: #22c55e; }
.eff-yellow { background: #eab308; }
.eff-red    { background: #ef4444; }
.warn-count-badge {
    background: #fef3c7; color: #92400e; font-size: 0.68rem;
    padding: 1px 7px; border-radius: 10px; margin-left: 6px; font-weight: 600;
}

/* ── Comparison winner badge ── */
.winner-badge {
    display: inline-block; background: #dcfce7; color: #15803d;
    padding: 2px 10px; border-radius: 12px; font-size: 0.75rem;
    font-weight: 600; margin-left: 8px;
}

/* ── Empty state card ── */
.empty-state {
    text-align: center; padding: 3rem 1rem; color: #64748b;
}
.empty-state-icon { font-size: 3rem; margin-bottom: 0.5rem; }
.empty-state-title {
    font-size: 1.1rem; font-weight: 600; color: #334155; margin-bottom: 0.5rem;
}
.empty-state-desc { font-size: 0.9rem; }

/* ── Warning severity variants ── */
.warn-critical {
    background: #fef2f2; border-left: 3px solid #ef4444;
    padding: 0.45rem 0.8rem; margin: 0.2rem 0;
    border-radius: 0 6px 6px 0; font-size: 0.85rem;
    white-space: pre-wrap; word-break: break-word;
}
.warn-info {
    background: #f0f9ff; border-left: 3px solid #38bdf8;
    padding: 0.45rem 0.8rem; margin: 0.2rem 0;
    border-radius: 0 6px 6px 0; font-size: 0.85rem;
    white-space: pre-wrap; word-break: break-word;
}

/* ── Disabled item placeholder ── */
.disabled-item {
    text-align: center; padding: 1.5rem; color: #94a3b8;
}
.disabled-item-icon { font-size: 1.5rem; margin-bottom: 0.25rem; }
.disabled-item-text { font-size: 0.85rem; }

/* ── Plan comparison cards ── */
.compare-card {
    background: #f8fafc; border: 1px solid #e2e8f0;
    border-radius: 10px; padding: 1rem 1.2rem; height: 100%;
}
.compare-card-rec {
    background: linear-gradient(135deg, #eff6ff 0%, #f0fdf4 100%);
    border: 2px solid #2563eb;
}
.compare-card-title {
    font-size: 0.95rem; font-weight: 700; color: #1e293b;
    padding-bottom: 0.5rem; margin-bottom: 0.6rem;
    border-bottom: 1px solid #e2e8f0;
}
.compare-row {
    display: flex; justify-content: space-between; align-items: baseline;
    font-size: 0.84rem; padding: 4px 0; color: #334155;
    border-bottom: 1px solid #f1f5f9;
}
.compare-row:last-child { border-bottom: none; }
.compare-val { font-weight: 700; color: #0f172a; text-align: right; }
.compare-better { color: #16a34a !important; }
.compare-worse  { color: #dc2626 !important; }
.compare-delta  { font-size: 0.75rem; font-weight: 400; color: #64748b; margin-left: 4px; }
</style>
""", unsafe_allow_html=True)


# ─────────────────────────────────────────────────────────────────────────────
# SESSION STATE — DEFAULTS
# ─────────────────────────────────────────────────────────────────────────────
_ITEM_DEFAULTS: dict[str, dict] = {
    "flat":       {"ready_width": 66.0,  "ready_length": 96.0,   "component_count": 1},
    "fitted":     {"ready_width": 39.0,  "ready_length": 75.0,   "component_count": 1,
                   "ready_drop": 14.0,   "elastic_type": ""},
    "pillowcase": {"ready_width": 20.0,  "ready_length": 32.0,   "component_count": 1,
                   "construction": "L_SHAPE"},
    "bag_front":  {"ready_width": 8.5,   "ready_length": 18.25,  "component_count": 1},
    "bag_back":   {"ready_width": 8.5,   "ready_length": 11.25,  "component_count": 1},
    "bag_part":   {"ready_width": 11.5,  "ready_length": 19.75,  "component_count": 1},
}

_MARGIN_DEFAULTS: dict[str, dict] = {
    "flat":       {"widthwise_margin": 2.0, "lw_top": 6.0, "lw_bottom": 1.5},
    "fitted":     {"tunnel_allowance": 1.0, "body_margin_w": 1.0, "body_margin_l": 1.0},
    "pillowcase": {"widthwise_margin": 2.0, "lw_top": 6.0, "lw_bottom": 0.75},
    "bag_front":  {"hem_all_around": 0.5},
    "bag_back":   {"hem_all_around": 0.5},
    "bag_part":   {"hem_all_around": 0.5},
}


def _sd(key, val):
    """Set a session_state default only if the key does not exist."""
    if key not in st.session_state:
        st.session_state[key] = val


def _init_ss():
    # Basic
    _sd("size",            "TWIN")
    _sd("fabric_type",     "solid")
    _sd("order_qty",       1000)
    _sd("greige_factor",   0.95)
    _sd("units",           "inches")
    _sd("price_per_meter", 0.0)
    _sd("run_label",       "")
    # Shrinkage (Stage 2 / Ready only — Stage 1 always 1.0)
    _sd("use_ready_shrink", False)
    _sd("ready_shrink_w",  1.0)
    _sd("ready_shrink_l",  1.0)
    # Widths
    _sd("avail_widths_str",    "106, 110, 118")
    _sd("opt_min",             90.0)
    _sd("opt_max",             150.0)
    # Advanced
    _sd("scenario_override",   "none")
    # Bag mode: "none" | "bag_part" | "front_back"
    _sd("bag_mode", "none")
    # Items
    for t, d in _ITEM_DEFAULTS.items():
        _sd(f"en_{t}",  t in ("flat", "fitted", "pillowcase"))
        for k, v in d.items():
            _sd(f"{t}_{k}", v)
        _sd(f"{t}_orientation",     "auto")
        _sd(f"{t}_use_margins",     False)
        _sd(f"{t}_separate_cloth",  False)
        for mk, mv in _MARGIN_DEFAULTS.get(t, {}).items():
            _sd(f"{t}_m_{mk}", mv)
    # Runtime
    _sd("last_result",      None)
    _sd("last_inputs",      None)
    _sd("last_run_id",      None)
    _sd("last_log_path",    None)
    _sd("last_error",       None)
    _sd("active_sample",    None)
    _sd("loaded_sample",    None)


# ─────────────────────────────────────────────────────────────────────────────
# SAMPLE LOADING
# ─────────────────────────────────────────────────────────────────────────────

@st.cache_data
def load_all_samples() -> list[dict]:
    entries: list[dict] = []
    for path in sorted(TEST_SAMPLES_DIR.glob("*.json")):
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            for idx, sample in enumerate(data.get("samples", [])):
                entries.append({
                    "display_label":    f"{path.stem} — {sample['label']}",
                    "file_stem":        path.stem,
                    "sample_index":     idx,
                    "label":            sample["label"],
                    "description":      sample.get("description", ""),
                    "plan":             sample["plan"],
                    "excel_reference":  sample.get("excel_reference", {}),
                    "excel_cuts":       sample.get("excel_cuts", {}),
                    "notes":            sample.get("notes", []),
                })
        except Exception:
            pass
    return entries


def _apply_sample(sample: dict):
    """Populate all session-state keys from a sample plan dict, then rerun."""
    ss = st.session_state
    plan = sample["plan"]

    # Basic
    ss["size"]          = plan["size"]
    ss["fabric_type"]   = plan["fabric_type"]
    ss["order_qty"]     = int(plan["order_qty"])
    ss["greige_factor"] = float(plan["greige_factor"])
    ss["units"]         = plan.get("units", "inches")
    ss["run_label"]     = sample["label"]

    # Shrinkage — Stage 2 (Ready) only; Stage 1 always 1.0
    rs = plan.get("ready_shrinkage")
    ss["use_ready_shrink"] = rs is not None
    if rs:
        ss["ready_shrink_w"] = float(rs.get("width",  1.0))
        ss["ready_shrink_l"] = float(rs.get("length", 1.0))

    # Widths
    avail = plan.get("available_widths")
    if isinstance(avail, list) and avail:
        ss["avail_widths_str"] = ", ".join(str(int(w) if w == int(w) else w) for w in avail)
    opt = plan.get("optimal_widths")
    if isinstance(opt, dict):
        ss["opt_min"] = float(opt["min"])
        ss["opt_max"] = float(opt["max"])
    elif isinstance(opt, list) and opt:
        # Convert explicit list to range using min/max
        ss["opt_min"] = float(min(opt))
        ss["opt_max"] = float(max(opt))

    # Scenario
    so = plan.get("scenario_override")
    ss["scenario_override"] = so if so else "none"

    # Items — disable all first
    for t in ITEM_TYPES:
        ss[f"en_{t}"] = False

    for t, spec in plan.get("items", {}).items():
        if t not in _ITEM_DEFAULTS:
            continue
        ss[f"en_{t}"]             = True
        ss[f"{t}_ready_width"]    = float(spec.get("ready_width", 0))
        ss[f"{t}_ready_length"]   = float(spec.get("ready_length", 0))
        ss[f"{t}_component_count"]= int(spec.get("component_count", 1))
        ori = spec.get("orientation")
        ss[f"{t}_orientation"]    = ori if ori in ("W/L", "L/L") else "auto"
        if t == "fitted":
            ss[f"{t}_ready_drop"]   = float(spec.get("ready_drop", 14.0))
            ss[f"{t}_elastic_type"] = spec.get("elastic_type") or ""
        if t == "pillowcase":
            ss[f"{t}_construction"] = spec.get("construction", "L_SHAPE")
        if t in BAG_TYPES:
            ss[f"{t}_separate_cloth"] = bool(spec.get("separate_cloth", False))
        # Margins
        mo = spec.get("margins_override")
        ss[f"{t}_use_margins"] = bool(mo)
        if mo:
            for mk, mv in mo.items():
                key = f"{t}_m_{mk}"
                if isinstance(mv, (int, float)):
                    ss[key] = float(mv)

    # Bag mode: derive from which bag items are present
    _plan_items = set(plan.get("items", {}).keys())
    if "bag_part" in _plan_items:
        ss["bag_mode"] = "bag_part"
    elif _plan_items & {"bag_front", "bag_back"}:
        ss["bag_mode"] = "front_back"
    else:
        ss["bag_mode"] = "none"

    ss["active_sample"] = sample["display_label"]
    ss["loaded_sample"] = sample
    st.rerun()


# ─────────────────────────────────────────────────────────────────────────────
# PLAN EXECUTION
# ─────────────────────────────────────────────────────────────────────────────

def _parse_widths(s: str) -> list[float]:
    vals = []
    for tok in s.split(","):
        tok = tok.strip()
        if tok:
            try:
                vals.append(float(tok))
            except ValueError:
                pass
    return vals


def _collect_margins(t: str) -> dict:
    ss = st.session_state
    md = _MARGIN_DEFAULTS.get(t, {})
    result = {}
    for mk in md:
        v = ss.get(f"{t}_m_{mk}")
        if v is not None:
            result[mk] = float(v)
    if t == "pillowcase":
        result["construction"] = ss.get(f"{t}_construction", "L_SHAPE")
    return result


def _build_kwargs() -> dict:
    ss = st.session_state

    # Widths
    avail = _parse_widths(ss.get("avail_widths_str", ""))
    opt   = [float(w) for w in range(int(ss.get("opt_min", 90)), int(ss.get("opt_max", 150)) + 1)]

    # Items
    items: dict = {}
    for t in ITEM_TYPES:
        if not ss.get(f"en_{t}", False):
            continue
        spec: dict = {
            "ready_width":     float(ss.get(f"{t}_ready_width", 20.0)),
            "ready_length":    float(ss.get(f"{t}_ready_length", 30.0)),
            "component_count": int(ss.get(f"{t}_component_count", 1)),
        }
        ori = ss.get(f"{t}_orientation", "auto")
        if ori in ("W/L", "L/L"):
            spec["orientation"] = ori
        if t == "fitted":
            spec["ready_drop"] = float(ss.get(f"{t}_ready_drop", 14.0))
            et = ss.get(f"{t}_elastic_type", "")
            if et:
                spec["elastic_type"] = et
        if t == "pillowcase":
            spec["construction"] = ss.get(f"{t}_construction", "L_SHAPE")
        if t in BAG_TYPES:
            spec["separate_cloth"] = bool(ss.get(f"{t}_separate_cloth", False))
        if ss.get(f"{t}_use_margins", False):
            spec["margins_override"] = _collect_margins(t)
        items[t] = spec

    so = ss.get("scenario_override", "none")
    return dict(
        size             = ss.get("size", "TWIN"),
        fabric_type      = ss.get("fabric_type", "solid"),
        order_qty        = int(ss.get("order_qty", 1000)),
        greige_factor    = float(ss.get("greige_factor", 0.95)),
        greige_shrinkage = {"width": 1.0, "length": 1.0},
        ready_shrinkage  = {
            "width":  float(ss.get("ready_shrink_w", 1.0)),
            "length": float(ss.get("ready_shrink_l", 1.0)),
        } if ss.get("use_ready_shrink") else None,
        available_widths = avail or None,
        optimal_widths   = opt or None,
        scenario_override= so if so not in (None, "none") else None,
        units            = ss.get("units", "inches"),
        items            = items,
        run_label        = ss.get("run_label") or None,
        price_per_meter  = float(ss.get("price_per_meter", 0.0)),
    )


def _run():
    ss = st.session_state
    ss["last_error"] = None
    try:
        kwargs = _build_kwargs()
        if not kwargs["items"]:
            ss["last_error"] = "Enable at least one item type before running."
            return

        # price_per_meter is display-only — remove before passing to plan_cut
        ppm = kwargs.pop("price_per_meter", 0.0)

        safe = re.sub(r"[^\w-]", "_", (kwargs.get("run_label") or "webapp"))[:50]
        log_dir = _ROOT / "logs" / safe
        log_dir.mkdir(parents=True, exist_ok=True)
        existing   = sorted(log_dir.glob("run_*.log"))
        log_path   = setup_logging(f"run_{len(existing)+1:03d}", log_dir=log_dir, console=False)

        result = plan_cut(**kwargs)
        kwargs["price_per_meter"] = ppm   # restore so it's saved in last_inputs

        run_id = save_run(
            label  = ss.get("run_label") or f"{kwargs['size']} {kwargs['fabric_type']}",
            inputs = kwargs,
            result = result,
        )
        ss["last_result"]   = result
        ss["last_inputs"]   = kwargs
        ss["last_run_id"]   = run_id
        ss["last_log_path"] = str(log_path)

    except Exception as exc:
        ss["last_error"]  = f"{type(exc).__name__}: {exc}"
        ss["last_result"] = None
        ss["last_log_path"] = None


# ─────────────────────────────────────────────────────────────────────────────
# DISPLAY HELPERS
# ─────────────────────────────────────────────────────────────────────────────

def _items_df(combo: dict) -> pd.DataFrame:
    """Build a styled item-breakdown DataFrame from a combo dict."""
    rows = []
    for it in combo.get("items", []):
        corner = (
            it.get("cloth_source") == "corner_waste"
            or it.get("orientation") == "corner_waste"
        )
        rows.append({
            "Item":      it["item_type"],
            "Orient":    "corner ♻" if corner else it.get("orientation", "—"),
            "Width":     "—" if corner or it.get("width") is None
                         else f'{it["width"]:.1f}"',
            "Eff%":      "—" if corner or it.get("efficiency") is None
                         else f'{it["efficiency"]*100:.2f}%',
            "MTR/set":   f'{it.get("mtr_per_set", 0.0):.4f} m',
            "Repeats":   "—" if corner or it.get("repeats") is None
                         else str(it["repeats"]),
            "_corner":   corner,
        })
    return pd.DataFrame(rows) if rows else pd.DataFrame()


def _style_items(df: pd.DataFrame):
    """Apply colour styling to item breakdown DataFrame."""
    display = df[["Item", "Orient", "Width", "Eff%", "MTR/set", "Repeats"]].copy()

    def hl(row):
        idx = row.name
        if idx < len(df) and df.iloc[idx]["_corner"]:
            return ["background-color:#f0fdf4;color:#15803d;font-style:italic"] * len(row)
        return [""] * len(row)

    return display.style.apply(hl, axis=1)


def _render_combo(combo: dict, mtr_delta: float | None = None):
    """Render KPI metrics + item table for a combo dict."""
    total_mtr = combo.get("total_mtr_per_set", 0)
    avg_eff   = combo.get("avg_marker_efficiency", 0)
    skus      = combo.get("greige_sku_count", 0)
    label     = combo.get("label", "—")
    widths    = [w for w in (combo.get("widths_used") or []) if w is not None]

    c1, c2, c3, c4 = st.columns(4)
    delta_str = f"{mtr_delta:+.4f} m" if mtr_delta is not None else None
    c1.metric("Total MTR/set",  f"{total_mtr:.4f} m", delta=delta_str, delta_color="inverse")
    c2.metric("Avg Efficiency", f"{avg_eff*100:.2f}%")
    c3.metric("Greige SKUs",    str(skus))
    c4.metric("Strategy",       label)

    if widths:
        st.caption("Widths used: " + ", ".join(f'{w:.0f}"' for w in widths))

    df = _items_df(combo)
    if not df.empty:
        st.dataframe(
            _style_items(df),
            hide_index=True,
            width="stretch",
            column_config={
                "Item":    st.column_config.TextColumn(width="small"),
                "Orient":  st.column_config.TextColumn(width="small"),
                "Width":   st.column_config.TextColumn(width="small"),
                "Eff%":    st.column_config.TextColumn(width="small"),
                "MTR/set": st.column_config.TextColumn(width="medium"),
                "Repeats": st.column_config.TextColumn(width="small"),
            },
        )


def _render_cut_dims(item_details: dict, excel_cuts: dict):
    rows = []
    for itype, d in item_details.items():
        if itype not in excel_cuts:
            continue
        vals = excel_cuts[itype]
        ew, el   = float(vals[0]), float(vals[1])
        ed       = float(vals[2]) if len(vals) > 2 else None
        cw       = d.get("cut_width",  0)
        cl       = d.get("cut_length", 0)
        cd       = d.get("cut_drop")
        mw = abs(cw - ew) < 0.05
        ml = abs(cl - el) < 0.05
        md = True if ed is None else (cd is not None and abs(cd - ed) < 0.05)
        rows.append({
            "Item":    itype,
            "Cut W":  f'{cw:.1f}"',
            "Excel W": f'{ew:.1f}" {"✓" if mw else "✗"}',
            "Cut L":  f'{cl:.1f}"',
            "Excel L": f'{el:.1f}" {"✓" if ml else "✗"}',
            "Cut D":  f'{cd:.1f}"'  if cd is not None else "—",
            "Excel D": f'{ed:.1f}" {"✓" if md else "✗"}' if ed is not None else "—",
            "Match":   "✓ OK" if mw and ml and md else "✗ DIFF",
            "_ok":     mw and ml and md,
        })
    if not rows:
        return

    df = pd.DataFrame(rows)
    disp = df[["Item", "Cut W", "Excel W", "Cut L", "Excel L", "Cut D", "Excel D", "Match"]]

    def hl_row(row):
        ok = df.iloc[row.name]["_ok"]
        bg = "#f0fdf4" if ok else "#fef2f2"
        return [f"background-color:{bg}"] * len(row)

    st.dataframe(disp.style.apply(hl_row, axis=1), hide_index=True, width="stretch")


def _fmt_v(v, dec=4):
    """Format a numeric value for table display; None → '—'."""
    if v is None:
        return "—"
    if isinstance(v, float):
        return f"{v:.{dec}f}"
    return str(v)


@st.cache_data(show_spinner=False)
def _get_rule_book():
    from src.cut_plan.rule_book import load_rule_book
    return load_rule_book()


def _build_detail_table(item_details: dict, inputs: dict | None, size: str) -> pd.DataFrame:
    """
    Build the detailed per-item cut plan DataFrame using the plant-team schema.
    Combines engine output (item_details) with input params and resolved margins.
    """
    inp_items = (inputs or {}).get("items", {})
    rule_book = _get_rule_book()
    rows = []

    for item_type, det in item_details.items():
        inp = inp_items.get(item_type, {})

        # Resolve margins
        mo = inp.get("margins_override")
        if mo:
            margins = mo
        else:
            try:
                sp = {}
                if item_type == "fitted":
                    et = inp.get("elastic_type") or ""
                    if et:
                        sp["elastic_type"] = et
                if item_type == "pillowcase":
                    sp["construction"] = inp.get("construction", "L_SHAPE")
                margins = _resolve_margins(item_type, size, rule_book=rule_book, **sp)
            except Exception:
                margins = {}

        # Margin fields — build a single human-readable string per item type
        def _fmt(v):
            return f"{v:.2f}" if v is not None else "?"

        if item_type == "fitted":
            bw  = margins.get("body_margin_w")
            bl  = margins.get("body_margin_l")
            tun = margins.get("tunnel_allowance")
            margins_str = f"BW:{_fmt(bw)}  BL:{_fmt(bl)}  Tunnel:{_fmt(tun)}"
        elif item_type in BAG_TYPES:
            hem = margins.get("hem_all_around")
            margins_str = f"Hem:{_fmt(hem)}"
        else:  # flat, pillowcase
            mw  = margins.get("widthwise_margin")
            mlt = margins.get("lw_top")
            mlb = margins.get("lw_bottom")
            tot = (mlt + mlb) if mlt is not None and mlb is not None else None
            margins_str = f"W:{_fmt(mw)}  Top:{_fmt(mlt)}  Bot:{_fmt(mlb)}  Total:{_fmt(tot)}"

        corner = det.get("orientation_used") == "corner_waste"

        rows.append({
            "Size":           size,
            "Item":           item_type,
            "Ready W":        inp.get("ready_width"),
            "Ready L":        inp.get("ready_length"),
            "Ready Drop":     inp.get("ready_drop"),
            "BW W":           det.get("bw_width"),
            "BW L":           det.get("bw_length"),
            "BW Drop":        det.get("bw_drop"),
            "Margins":        margins_str,
            "Cut W":          det.get("cut_width"),
            "Cut L":          det.get("cut_length"),
            "Cut Drop":       det.get("cut_drop"),
            "Fabric W":       det.get("fabric_width"),
            "Greige W":       det.get("greige_width"),
            "Pattern":        "corner ♻" if corner else det.get("cutting_pattern"),
            "Repeats":        None if corner else det.get("repeats"),
            "Count/Set":      inp.get("component_count", 1),
            "MTR Req":        det.get("mtr_required"),
            "MTR Cons":       det.get("mtr_consumed"),
            "Waste":          det.get("waste"),
            "Efficiency":     det.get("marker_efficiency"),
            "_corner":        corner,
        })

    return pd.DataFrame(rows) if rows else pd.DataFrame()


def _render_plan_table(title: str, item_details: dict, inputs: dict | None,
                       size: str, is_recommended: bool = False):
    """Render one plan's full detailed cut table (user-track or optimal)."""
    winner = "<span class='winner-badge'>Recommended</span>" if is_recommended else ""
    st.markdown(
        f"<div class='section-hdr'>{title} {winner}</div>",
        unsafe_allow_html=True,
    )

    df = _build_detail_table(item_details, inputs, size)
    if df.empty:
        st.caption("No item details available.")
        return

    display_cols = [
        "Size", "Item",
        "Ready W", "Ready L", "Ready Drop",
        "BW W", "BW L", "BW Drop",
        "Margins",
        "Cut W", "Cut L", "Cut Drop",
        "Fabric W", "Greige W",
        "Pattern", "Repeats", "Count/Set",
        "MTR Req", "MTR Cons", "Waste", "Efficiency",
    ]
    disp = df[display_cols].copy()

    def hl_plan(row):
        idx = row.name
        if idx < len(df) and df.iloc[idx]["_corner"]:
            return ["background-color:#f0fdf4;color:#15803d;font-style:italic"] * len(row)
        return [""] * len(row)

    col_cfg = {
        "Ready W":        st.column_config.NumberColumn("Ready W",   format="%.2f"),
        "Ready L":        st.column_config.NumberColumn("Ready L",   format="%.2f"),
        "Ready Drop":     st.column_config.NumberColumn("Ready Drop",format="%.2f"),
        "BW W":           st.column_config.NumberColumn("BW W",      format="%.4f"),
        "BW L":           st.column_config.NumberColumn("BW L",      format="%.4f"),
        "BW Drop":        st.column_config.NumberColumn("BW Drop",   format="%.4f"),
        "Margins":        st.column_config.TextColumn("Margins"),
        "Cut W":          st.column_config.NumberColumn("Cut W",     format="%.4f"),
        "Cut L":          st.column_config.NumberColumn("Cut L",     format="%.4f"),
        "Cut Drop":       st.column_config.NumberColumn("Cut Drop",  format="%.4f"),
        "Fabric W":       st.column_config.NumberColumn("Fabric W",  format="%.2f"),
        "Greige W":       st.column_config.NumberColumn("Greige W",  format="%.4f"),
        "MTR Req":        st.column_config.NumberColumn("MTR Req",   format="%.4f m"),
        "MTR Cons":       st.column_config.NumberColumn("MTR Cons",  format="%.4f m"),
        "Waste":          st.column_config.NumberColumn("Waste",     format="%.4f m"),
        "Efficiency":     st.column_config.NumberColumn("Efficiency",format="%.2f%%"),
    }

    st.dataframe(
        disp.style.apply(hl_plan, axis=1),
        hide_index=True,
        width="stretch",
        column_config=col_cfg,
    )


def _render_excel_ref(er: dict):
    key_map = [
        ("flat_mtr",      "Flat"),
        ("fitted_mtr",    "Fitted"),
        ("pillow_mtr",    "Pillow"),
        ("lycra_mtr",     "Lycra"),
        ("bag_mtr",       "Bag"),
        ("bag_front_mtr", "Bag Front"),
        ("bag_back_mtr",  "Bag Back"),
    ]
    rows = [{"Item": name, "Excel MTR": f'{er[k]:.3f} m'}
            for k, name in key_map if k in er]
    if rows:
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")

    c1, c2 = st.columns(2)
    if "total_satin_mtr" in er:
        c1.metric("Excel Total (Satin)", f'{er["total_satin_mtr"]:.3f} m')
    if "pipeline_items_mtr" in er:
        c2.metric("Pipeline Items", f'{er["pipeline_items_mtr"]:.3f} m')

    excl = er.get("excluded_items", [])
    if excl:
        st.caption(f'Excluded items: {", ".join(excl)}')


# ─────────────────────────────────────────────────────────────────────────────
def _render_comparison_summary(result: dict, price_per_meter: float = 0.0):
    """Side-by-side metric cards comparing User-Track vs Optimal Search."""
    user_r = (result.get("user_requested") or {}).get("best") or {}
    opt_r  = (result.get("optimal") or {}).get("best") or {}
    user_mtr = user_r.get("total_mtr_per_set")
    opt_mtr  = opt_r.get("total_mtr_per_set")

    # Need both plans to show a comparison
    if user_mtr is None or opt_mtr is None:
        return

    rec_src   = result.get("recommendation", {}).get("source", "")
    order_qty = result.get("order_qty", 0)

    st.markdown("<div class='section-hdr'>📊 Plan Comparison</div>",
                unsafe_allow_html=True)

    col1, col2 = st.columns(2)
    plans = [
        (col1, "👤 User-Track Plan",          user_r, rec_src == "user_requested", opt_mtr),
        (col2, "🎯 Exhaustive Search Optimal", opt_r,  rec_src == "optimal",       user_mtr),
    ]

    for col, label, r, is_rec, other_mtr in plans:
        mtr = r.get("total_mtr_per_set", 0)

        # MTR delta vs the other plan
        mtr_diff = mtr - other_mtr
        if abs(mtr_diff) < 0.0001:
            mtr_delta_html = "<span class='compare-delta'>(same)</span>"
            mtr_cls = "compare-val"
        elif mtr_diff < 0:
            mtr_delta_html = f"<span class='compare-delta compare-better'>({mtr_diff:+.4f} m)</span>"
            mtr_cls = "compare-val compare-better"
        else:
            mtr_delta_html = f"<span class='compare-delta compare-worse'>({mtr_diff:+.4f} m)</span>"
            mtr_cls = "compare-val compare-worse"

        # Cost rows
        cost_rows_html = ""
        if price_per_meter > 0:
            cost_set   = mtr * price_per_meter
            total_cost = cost_set * order_qty
            cost_rows_html = (
                f"<div class='compare-row'>"
                f"<span>Cost / set</span>"
                f"<span class='compare-val'>&#8377;{cost_set:,.2f}</span>"
                f"</div>"
                f"<div class='compare-row'>"
                f"<span>Total order cost ({order_qty:,} pcs)</span>"
                f"<span class='compare-val'>&#8377;{total_cost:,.2f}</span>"
                f"</div>"
            )

        rec_badge = "<span class='winner-badge'>Recommended</span>" if is_rec else ""
        card_cls  = "compare-card compare-card-rec" if is_rec else "compare-card"

        col.markdown(
            f"<div class='{card_cls}'>"
            f"<div class='compare-card-title'>{label} {rec_badge}</div>"
            f"<div class='compare-row'>"
            f"<span>Metres / set</span>"
            f"<span class='{mtr_cls}'>{mtr:.4f} m {mtr_delta_html}</span>"
            f"</div>"
            f"{cost_rows_html}"
            f"</div>",
            unsafe_allow_html=True,
        )


# ─────────────────────────────────────────────────────────────────────────────
# RESULTS RENDERER  (used in Results tab, History tab, and sidebar detail)
# ─────────────────────────────────────────────────────────────────────────────

def render_results(
    result: dict,
    sample: dict | None = None,
    log_path: str | None = None,
    inputs: dict | None = None,
):
    rec   = result.get("recommendation", {})
    rec_r = rec.get("result")
    size  = result.get("size", "")
    src   = rec.get("source", "—")
    ppm   = float((inputs or {}).get("price_per_meter", 0.0))
    order_qty = result.get("order_qty", 0)

    # ── Run header ────────────────────────────────────────────────────────
    badge = (f"<span class='sample-badge'>📂 {sample['file_stem']}</span>"
             if sample else "")
    st.markdown(
        f"<div class='run-header'>{size} "
        f"<span style='font-weight:400;color:#475569;font-size:0.9rem;'>"
        f"• {result.get('fabric_type','')}&nbsp; • "
        f"{result.get('order_qty',0):,} pcs&nbsp; • {result.get('units','')}"
        f"</span>{badge}</div>",
        unsafe_allow_html=True,
    )
    if sample and sample.get("description"):
        st.caption(sample["description"])

    # ── Recommendation card ───────────────────────────────────────────────
    same       = rec.get("same_as_user_request", False)
    reason     = rec.get("reason", "")
    src_icon   = "🎯" if src == "optimal" else "👤" if src == "user_requested" else "⚖️"
    same_html  = ("<span style='color:#16a34a'>✅ matches user request</span>"
                  if same else
                  "<span style='color:#d97706'>↗ differs from user request</span>")

    # Summary KPIs for the recommendation card
    if rec_r:
        tot_mtr = rec_r.get("total_mtr_per_set", 0)
        avg_eff = rec_r.get("avg_marker_efficiency", 0)
        skus    = rec_r.get("greige_sku_count", 0)
        eff_pct = avg_eff * 100
        eff_color = "#16a34a" if eff_pct >= 95 else "#ca8a04" if eff_pct >= 90 else "#dc2626"
        eff_badge = (f"<span style='float:right;background:{eff_color};color:#fff;"
                     f"padding:3px 12px;border-radius:12px;font-size:0.82rem;"
                     f"font-weight:700;'>{eff_pct:.1f}% eff</span>")
        kpi_html = (f"<span style='margin-right:1.5rem;font-size:0.85rem;color:#334155;'>"
                    f"📦 <strong>{tot_mtr:.4f} m</strong> MTR/set &nbsp; "
                    f"🧮 <strong>{skus}</strong> SKU(s)</span>")
    else:
        eff_badge = ""
        kpi_html  = ""

    st.markdown(
        f"<div class='rec-card'>"
        f"<div class='rec-title'>RECOMMENDATION {eff_badge}</div>"
        f"<div class='rec-meta'>"
        f"{src_icon} Source: <strong>{src}</strong> &nbsp;|&nbsp; {same_html}"
        f"</div>"
        f"<hr style='margin:6px 0;border:none;border-top:1px solid #e2e8f0;'>"
        f"<div class='rec-reason'>💬 {reason}</div>"
        f"<div style='margin-top:8px;'>{kpi_html}</div>"
        f"</div>",
        unsafe_allow_html=True,
    )

    if not rec_r:
        st.warning("No recommendation result available.")
        return

    st.markdown("")

    # ── Comparison summary cards ──────────────────────────────────────────
    _render_comparison_summary(result, ppm)
    st.markdown("")

    # ── User-Track Plan table ─────────────────────────────────────────────
    user_det = result.get("user_requested", {}).get("item_details", {})
    if user_det:
        _render_plan_table(
            "👤 User-Track Plan",
            user_det, inputs, size,
            is_recommended=(src == "user_requested"),
        )

    # ── Exhaustive Search Optimal table ──────────────────────────────────
    opt_det = result.get("optimal", {}).get("item_details", {})
    if opt_det and opt_det != user_det:
        _render_plan_table(
            "🎯 Exhaustive Search Optimal",
            opt_det, inputs, size,
            is_recommended=(src == "optimal"),
        )

    # ── Cut dimensions vs Excel ───────────────────────────────────────────
    if sample and sample.get("excel_cuts"):
        item_det = rec.get("item_details", {})
        if item_det:
            st.markdown("<div class='section-hdr'>Cut Dimensions vs Excel Reference</div>",
                        unsafe_allow_html=True)
            _render_cut_dims(item_det, sample["excel_cuts"])

    # ── Excel reference values ────────────────────────────────────────────
    if sample and sample.get("excel_reference"):
        with st.expander("📋 Excel Reference Values", expanded=False):
            _render_excel_ref(sample["excel_reference"])

    # ── Warnings ─────────────────────────────────────────────────────────
    warnings = result.get("warnings", [])
    if warnings:
        st.markdown(
            f"<div class='section-hdr'>⚠ Warnings ({len(warnings)})</div>",
            unsafe_allow_html=True,
        )
        for w in warnings:
            wl = w.lower()
            if any(k in wl for k in ("error", "fail", "invalid", "exceed")):
                cls = "warn-critical"
            elif any(k in wl for k in ("note", "info", "optional", "corner_recovery")):
                cls = "warn-info"
            else:
                cls = "warn-item"
            st.markdown(f"<div class='{cls}'>{w}</div>", unsafe_allow_html=True)

    # ── Sample notes ─────────────────────────────────────────────────────
    if sample and sample.get("notes"):
        with st.expander("📝 Sample Notes", expanded=False):
            for note in sample["notes"]:
                st.markdown(f"<div class='note-item'>{note}</div>", unsafe_allow_html=True)

    # ── Log path ─────────────────────────────────────────────────────────
    if log_path:
        st.caption(f"📁 Log file: {log_path}")


# ─────────────────────────────────────────────────────────────────────────────
# SIDEBAR
# ─────────────────────────────────────────────────────────────────────────────

def _render_sidebar():
    with st.sidebar:
        st.markdown(
            "<div style='text-align:center; padding:0.5rem 0 0.25rem;'>"
            "<span style='font-size:2.2rem;'>🧵</span><br>"
            "<span style='font-weight:700; font-size:1.15rem; color:#1e293b;'>Cut Planner</span><br>"
            "<span style='font-size:0.75rem; color:#64748b;'>Textile Manufacturing Optimizer</span>"
            "</div>",
            unsafe_allow_html=True,
        )
        st.divider()

        # ── Sample loader ───────────────────────────────────────────────
        st.markdown("**📂 Load Sample**")
        all_samples  = load_all_samples()
        labels       = ["— select —"] + [s["display_label"] for s in all_samples]
        sel          = st.selectbox("Samples", labels, label_visibility="collapsed")
        if st.button("⬇  Load Sample", use_container_width=True, type="secondary"):
            if sel != "— select —":
                idx = labels.index(sel) - 1
                _apply_sample(all_samples[idx])   # calls st.rerun() internally

        active = st.session_state.get("active_sample")
        if active:
            short = active.split(" — ", 1)[-1][:45]
            st.success(f"Loaded: {short}")

        st.divider()

        # ── Recent runs ─────────────────────────────────────────────────
        st.markdown("**🕐 Recent Runs**")
        history = load_history(limit=8)
        if not history:
            st.caption("No runs yet.")
        else:
            for entry in history:
                ts  = entry["timestamp"][:16].replace("T", " ")
                rs  = entry.get("result_summary", {})
                mtr = rs.get("total_mtr")
                eff = rs.get("avg_efficiency")
                n_w = len(rs.get("warnings", []))
                mtr_str = f"{mtr:.3f} m" if isinstance(mtr, (int, float)) else "—"
                # Efficiency color dot
                if isinstance(eff, (int, float)):
                    eff_pct = eff * 100
                    dot_cls = "eff-green" if eff_pct >= 95 else "eff-yellow" if eff_pct >= 90 else "eff-red"
                    eff_str = f"{eff_pct:.1f}%"
                else:
                    dot_cls = "eff-yellow"
                    eff_str = "—"
                warn_html = (f"<span class='warn-count-badge'>{n_w}w</span>" if n_w else "")
                short_label = entry.get("label", "—")[:28]
                st.markdown(
                    f"<div class='run-entry'>"
                    f"<div class='run-entry-label'>"
                    f"<span class='eff-dot {dot_cls}'></span> {short_label}{warn_html}</div>"
                    f"<div class='run-entry-meta'>{ts} &nbsp;·&nbsp; {mtr_str} &nbsp;·&nbsp; {eff_str}</div>"
                    f"</div>",
                    unsafe_allow_html=True,
                )
                if st.button("View", key=f"_sb_{entry['run_id']}", use_container_width=True):
                    st.session_state["_view_run"] = entry["run_id"]
                    st.rerun()


# ─────────────────────────────────────────────────────────────────────────────
# CONFIGURE TAB
# ─────────────────────────────────────────────────────────────────────────────

def _render_configure():
    ss = st.session_state

    # ── Basic Settings ──────────────────────────────────────────────────
    with st.container(border=True):
        st.markdown("<div class='section-hdr' style='margin-top:0'>📋 Basic Settings</div>",
                    unsafe_allow_html=True)
        c1, c2, c3, c4, c5, c6 = st.columns([1.4, 1.1, 1.1, 1.1, 1.3, 1.0])

        _cur_size = ss.get("size", "TWIN")
        new_size  = c1.selectbox(
            "Bed Size", VALID_SIZES,
            index=VALID_SIZES.index(_cur_size) if _cur_size in VALID_SIZES else 0,
        )
        ss["size"] = new_size

        _fab_opts = ["solid", "pattern"]
        new_fab = c2.radio(
            "Fabric Type", _fab_opts,
            index=_fab_opts.index(ss.get("fabric_type", "solid")),
            horizontal=True,
        )
        ss["fabric_type"] = new_fab

        new_qty = c3.number_input(
            "Order Qty (pcs)", min_value=1, max_value=1_000_000, step=100,
            value=int(ss.get("order_qty", 1000)),
        )
        ss["order_qty"] = new_qty

        new_ppm = c4.number_input(
            "Price / Meter (\u20b9)", min_value=0.0, max_value=10_000.0, step=0.5, format="%.2f",
            value=float(ss.get("price_per_meter", 0.0)),
            help="Fabric cost per metre in Rupees. Leave 0 to hide cost calculations.",
        )
        ss["price_per_meter"] = new_ppm

        new_gf = c5.number_input(
            "Greige Factor", min_value=0.5, max_value=1.0, step=0.001, format="%.4f",
            value=float(ss.get("greige_factor", 0.95)),
            help="Ratio of ready width to greige width (e.g. 0.95 = fabric shrinks 5%)",
        )
        ss["greige_factor"] = new_gf

        _unit_opts = ["inches", "cm"]
        new_units = c6.radio(
            "Units", _unit_opts,
            index=_unit_opts.index(ss.get("units", "inches")),
        )
        ss["units"] = new_units
    u_lbl = ss["units"]

    # ── Shrinkage (Ready only) ───────────────────────────────────────────
    with st.container(border=True):
        st.markdown("<div class='section-hdr' style='margin-top:0'>📐 Shrinkage</div>",
                    unsafe_allow_html=True)
        sh1, sh2, sh3 = st.columns([2, 1, 1])
        ss["use_ready_shrink"] = sh1.checkbox(
            "Apply Ready Shrinkage",
            value=bool(ss.get("use_ready_shrink", False)),
            help="Enable if fabric dimensions change between greige and ready state.",
        )
        if ss["use_ready_shrink"]:
            ss["ready_shrink_w"] = sh2.number_input(
                f"Width factor ({u_lbl})", min_value=0.5, max_value=1.0,
                step=0.001, format="%.4f",
                value=float(ss.get("ready_shrink_w", 1.0)),
                help="Width shrinkage (1.0 = no shrink)",
            )
            ss["ready_shrink_l"] = sh3.number_input(
                f"Length factor ({u_lbl})", min_value=0.5, max_value=1.0,
                step=0.001, format="%.4f",
                value=float(ss.get("ready_shrink_l", 1.0)),
                help="Length shrinkage (1.0 = no shrink)",
            )
        else:
            sh2.caption("Width: 1.0 (none)")
            sh3.caption("Length: 1.0 (none)")

    # ── Fabric Widths ───────────────────────────────────────────────────
    with st.container(border=True):
        st.markdown("<div class='section-hdr' style='margin-top:0'>📏 Fabric Widths</div>",
                    unsafe_allow_html=True)
        wc1, wc2 = st.columns(2)

        with wc1:
            new_avail = st.text_input(
                f"Available widths ({u_lbl}, comma-separated)",
                value=ss.get("avail_widths_str", "106, 110, 118"),
                placeholder="e.g. 106, 110, 118",
                help="Widths available in the plant. These drive the User-Track plan.",
            )
            ss["avail_widths_str"] = new_avail
            avail_parsed = _parse_widths(new_avail)
            if new_avail.strip() and not avail_parsed:
                st.error("Invalid width values")
            elif avail_parsed:
                st.caption(f"{len(avail_parsed)} width(s): " +
                           ", ".join(f'{w:.0f}"' for w in avail_parsed))

        with wc2:
            st.markdown(f"**Optimal search range ({u_lbl})**",
                        help="Every integer width in this range is searched for the optimal plan.")
            ow1, ow2 = st.columns(2)
            ss["opt_min"] = ow1.number_input(
                "Min", min_value=10.0, max_value=500.0, step=1.0,
                value=float(ss.get("opt_min", 90.0)),
            )
            ss["opt_max"] = ow2.number_input(
                "Max", min_value=10.0, max_value=500.0, step=1.0,
                value=float(ss.get("opt_max", 150.0)),
            )
            n_opt = max(0, int(ss["opt_max"]) - int(ss["opt_min"]) + 1)
            st.caption(f"Searching {n_opt} widths ({ss['opt_min']:.0f}\" – {ss['opt_max']:.0f}\")")

    # ── Advanced ────────────────────────────────────────────────────────
    with st.expander("⚙️ Advanced Settings", expanded=False):
        adv1, adv2 = st.columns(2)
        _so_opts = ["none", "A — force grouped (1 SKU)"]
        _so_cur  = ss.get("scenario_override", "none")
        _so_idx  = 1 if _so_cur == "A" else 0
        new_so = adv1.radio(
            "Scenario Override", _so_opts, index=_so_idx,
            help="'A' forces the recommendation to use a single greige width for all items.",
        )
        ss["scenario_override"] = "A" if new_so.startswith("A") else "none"

        new_label = adv2.text_input(
            "Run Label (optional)",
            value=ss.get("run_label", ""),
            placeholder="e.g. TWIN 300TC Bulk Jan 2026",
            help="Appears in log file name and run history.",
        )
        ss["run_label"] = new_label

    # ── Items ────────────────────────────────────────────────────────────
    with st.container(border=True):
        st.markdown("<div class='section-hdr' style='margin-top:0'>🧵 Item Configuration</div>",
                    unsafe_allow_html=True)

        # Bag panel mode selector
        _bag_opts = ["None", "Bag Part (single panel)", "Bag Front + Back (separate panels)"]
        _bag_cur  = ss.get("bag_mode", "none")
        _bag_idx  = 1 if _bag_cur == "bag_part" else 2 if _bag_cur == "front_back" else 0
        new_bag_mode = st.radio(
            "Bag Panels", _bag_opts, index=_bag_idx, horizontal=True,
            help="Choose which bag panel configuration to use. Bag Part and Front/Back are mutually exclusive.",
        )
        _bm = "bag_part" if new_bag_mode.startswith("Bag Part") else \
              "front_back" if new_bag_mode.startswith("Bag Front") else "none"
        ss["bag_mode"] = _bm
        # Sync bag enable flags
        ss["en_bag_part"]  = (_bm == "bag_part")
        ss["en_bag_front"] = (_bm == "front_back")
        ss["en_bag_back"]  = (_bm == "front_back")

        # Show tabs for non-bag items + active bag items only
        _active_types = [t for t in ITEM_TYPES
                         if t not in BAG_TYPES or ss.get(f"en_{t}", False)]
        if not _active_types:
            _active_types = [t for t in ITEM_TYPES if t not in BAG_TYPES]
        tabs = st.tabs([_ITEM_LABELS[t] for t in _active_types])
        for tab, t in zip(tabs, _active_types):
            with tab:
                _render_item(t, u_lbl)

    # ── Run button ───────────────────────────────────────────────────────
    st.markdown("")
    btn_col, msg_col = st.columns([1, 4])
    with btn_col:
        run_clicked = st.button("▶  Run Cut Plan", type="primary", use_container_width=True)
    if run_clicked:
        with st.status("Computing cut plan...", expanded=True) as status:
            _run()
            if ss.get("last_error"):
                status.update(label="Run failed", state="error", expanded=True)
            else:
                n_combos = len((ss.get("last_result") or {}).get("ranked_results", []))
                status.update(label=f"Complete — evaluated {n_combos} combinations",
                              state="complete", expanded=False)

    err = ss.get("last_error")
    if err:
        msg_col.error(err)
    elif ss.get("last_result"):
        n_w = len(ss["last_result"].get("warnings", []))
        rec_r = ss["last_result"]["recommendation"].get("result")
        mtr_str = f"{rec_r['total_mtr_per_set']:.4f} m" if rec_r else "—"
        if n_w:
            msg_col.warning(f"Done — {mtr_str} total MTR • {n_w} warning(s). See **Results** tab.")
        else:
            msg_col.success(f"Done — {mtr_str} total MTR. See **Results** tab.")


def _render_item(t: str, u_lbl: str):
    ss = st.session_state

    # Bag items are always enabled when shown (tab only appears when bag mode is active)
    if t not in BAG_TYPES:
        new_en = st.checkbox(
            f"Enable {_ITEM_LABELS[t]}",
            value=bool(ss.get(f"en_{t}", False)),
            key=f"_chk_{t}",
        )
        ss[f"en_{t}"] = new_en

        if not new_en:
            st.markdown(
                f"<div class='disabled-item'>"
                f"<div class='disabled-item-icon'>🚫</div>"
                f"<div class='disabled-item-text'>{_ITEM_LABELS[t]} is not included in this plan</div>"
                f"</div>",
                unsafe_allow_html=True,
            )
            return

    # Dimensions
    d1, d2, d3 = st.columns(3)
    ss[f"{t}_ready_width"] = d1.number_input(
        f"Ready Width ({u_lbl})", min_value=0.5, max_value=400.0, step=0.25,
        value=float(ss.get(f"{t}_ready_width", 20.0)),
        key=f"_rw_{t}",
    )
    ss[f"{t}_ready_length"] = d2.number_input(
        f"Ready Length ({u_lbl})", min_value=0.5, max_value=600.0, step=0.25,
        value=float(ss.get(f"{t}_ready_length", 30.0)),
        key=f"_rl_{t}",
    )
    ss[f"{t}_component_count"] = d3.number_input(
        "Count per Set", min_value=1, max_value=10, step=1,
        value=int(ss.get(f"{t}_component_count", 1)),
        help="e.g. 2 for a queen set with 2 pillowcases",
        key=f"_cc_{t}",
    )

    # Orientation
    _ori_opts = ["auto", "W/L", "L/L"]
    _ori_cur  = ss.get(f"{t}_orientation", "auto")
    new_ori = st.radio(
        "Cutting Orientation", _ori_opts,
        index=_ori_opts.index(_ori_cur) if _ori_cur in _ori_opts else 0,
        horizontal=True,
        help="'auto' = planner picks best orientation. Set explicitly for patterned fabric.",
        key=f"_ori_{t}",
    )
    ss[f"{t}_orientation"] = new_ori

    # Item-specific fields
    if t == "fitted":
        f1, f2 = st.columns(2)
        ss[f"{t}_ready_drop"] = f1.number_input(
            f"Ready Drop ({u_lbl})", min_value=0.5, max_value=60.0, step=0.25,
            value=float(ss.get(f"{t}_ready_drop", 14.0)),
            help="Height of the fitted sheet skirt/drop",
            key=f"_drop_{t}",
        )
        _et_opts = ["", "simple", "welfit", "T-shape"]
        _et_cur  = ss.get(f"{t}_elastic_type", "")
        ss[f"{t}_elastic_type"] = f2.selectbox(
            "Elastic Type", _et_opts,
            index=_et_opts.index(_et_cur) if _et_cur in _et_opts else 0,
            help="Affects tunnel allowance lookup. Leave blank to use rule book default.",
            key=f"_et_{t}",
        )

    if t == "pillowcase":
        _const_opts = ["L_SHAPE", "U_SHAPE"]
        _const_cur  = ss.get(f"{t}_construction", "L_SHAPE")
        new_const = st.radio(
            "Construction", _const_opts,
            index=_const_opts.index(_const_cur) if _const_cur in _const_opts else 0,
            horizontal=True,
            help="L_SHAPE: fabric folded widthwise (cut_width = 2×ready_width). "
                 "U_SHAPE: fabric folded lengthwise (cut_length = 2×ready_length).",
            key=f"_const_{t}",
        )
        ss[f"{t}_construction"] = new_const

    if t in BAG_TYPES:
        new_sc = st.checkbox(
            "Use separate cloth (bypass corner recovery)",
            value=bool(ss.get(f"{t}_separate_cloth", False)),
            help="By default, bag panels are cut from fitted corner cutouts at zero MTR cost. "
                 "Enable this to allocate fresh fabric for the bag.",
            key=f"_sc_{t}",
        )
        ss[f"{t}_separate_cloth"] = new_sc

    # Margins override
    with st.expander("✂️ Customize Margins", expanded=bool(ss.get(f"{t}_use_margins", False))):
        new_um = st.checkbox(
            "Override rule book margins",
            value=bool(ss.get(f"{t}_use_margins", False)),
            key=f"_um_{t}",
        )
        ss[f"{t}_use_margins"] = new_um
        if new_um:
            _render_margins(t, u_lbl)


def _render_margins(t: str, u_lbl: str):
    ss  = st.session_state
    mds = _MARGIN_DEFAULTS.get(t, {})

    if t == "flat":
        m1, m2, m3 = st.columns(3)
        ss[f"{t}_m_widthwise_margin"] = m1.number_input(
            f"Widthwise Margin ({u_lbl})", min_value=0.0, step=0.25,
            value=float(ss.get(f"{t}_m_widthwise_margin", mds.get("widthwise_margin", 2.0))),
            key=f"_m_wm_{t}",
        )
        ss[f"{t}_m_lw_top"] = m2.number_input(
            f"Lengthwise Top ({u_lbl})", min_value=0.0, step=0.25,
            value=float(ss.get(f"{t}_m_lw_top", mds.get("lw_top", 6.0))),
            key=f"_m_lt_{t}",
        )
        ss[f"{t}_m_lw_bottom"] = m3.number_input(
            f"Lengthwise Bottom ({u_lbl})", min_value=0.0, step=0.25,
            value=float(ss.get(f"{t}_m_lw_bottom", mds.get("lw_bottom", 1.5))),
            key=f"_m_lb_{t}",
        )

    elif t == "fitted":
        m1, m2, m3 = st.columns(3)
        ss[f"{t}_m_tunnel_allowance"] = m1.number_input(
            f"Tunnel Allowance ({u_lbl})", min_value=0.0, step=0.25,
            value=float(ss.get(f"{t}_m_tunnel_allowance", mds.get("tunnel_allowance", 1.0))),
            key=f"_m_ta_{t}",
        )
        ss[f"{t}_m_body_margin_w"] = m2.number_input(
            f"Body Margin W ({u_lbl})", min_value=0.0, step=0.25,
            value=float(ss.get(f"{t}_m_body_margin_w", mds.get("body_margin_w", 1.0))),
            key=f"_m_bmw_{t}",
        )
        ss[f"{t}_m_body_margin_l"] = m3.number_input(
            f"Body Margin L ({u_lbl})", min_value=0.0, step=0.25,
            value=float(ss.get(f"{t}_m_body_margin_l", mds.get("body_margin_l", 1.0))),
            key=f"_m_bml_{t}",
        )

    elif t == "pillowcase":
        m1, m2, m3 = st.columns(3)
        ss[f"{t}_m_widthwise_margin"] = m1.number_input(
            f"Widthwise Margin ({u_lbl})", min_value=0.0, step=0.25,
            value=float(ss.get(f"{t}_m_widthwise_margin", mds.get("widthwise_margin", 2.0))),
            key=f"_m_wm_{t}",
        )
        ss[f"{t}_m_lw_top"] = m2.number_input(
            f"Lengthwise Top ({u_lbl})", min_value=0.0, step=0.25,
            value=float(ss.get(f"{t}_m_lw_top", mds.get("lw_top", 6.0))),
            key=f"_m_lt_{t}",
        )
        ss[f"{t}_m_lw_bottom"] = m3.number_input(
            f"Lengthwise Bottom ({u_lbl})", min_value=0.0, step=0.25,
            value=float(ss.get(f"{t}_m_lw_bottom", mds.get("lw_bottom", 0.75))),
            key=f"_m_lb_{t}",
        )

    elif t in BAG_TYPES:
        ss[f"{t}_m_hem_all_around"] = st.number_input(
            f"Hem All Around ({u_lbl})", min_value=0.0, step=0.125,
            value=float(ss.get(f"{t}_m_hem_all_around", mds.get("hem_all_around", 0.5))),
            key=f"_m_ha_{t}",
        )


# ─────────────────────────────────────────────────────────────────────────────
# RESULTS TAB
# ─────────────────────────────────────────────────────────────────────────────

def _render_results_tab():
    ss = st.session_state
    err = ss.get("last_error")
    if err:
        st.error(f"Last run failed: {err}")
        return

    result = ss.get("last_result")
    if not result:
        st.markdown(
            "<div class='empty-state'>"
            "<div class='empty-state-icon'>📊</div>"
            "<div class='empty-state-title'>No Results Yet</div>"
            "<div class='empty-state-desc'>"
            "Configure your cut plan in the <strong>Configure</strong> tab "
            "and click <strong>Run Cut Plan</strong> to see results here."
            "</div></div>",
            unsafe_allow_html=True,
        )
        return

    render_results(
        result,
        sample   = ss.get("loaded_sample"),
        log_path = ss.get("last_log_path"),
        inputs   = ss.get("last_inputs"),
    )


# ─────────────────────────────────────────────────────────────────────────────
# HISTORY TAB
# ─────────────────────────────────────────────────────────────────────────────

def _render_history_tab():
    ss       = st.session_state
    history  = load_history(limit=50)

    if not history:
        st.markdown(
            "<div class='empty-state'>"
            "<div class='empty-state-icon'>📜</div>"
            "<div class='empty-state-title'>No Run History</div>"
            "<div class='empty-state-desc'>"
            "Run a cut plan to start building history. "
            "Each run is saved automatically."
            "</div></div>",
            unsafe_allow_html=True,
        )
        return

    st.markdown(f"**{len(history)} run(s) recorded** (most recent first)")

    # Summary table
    rows = []
    for i, entry in enumerate(history, 1):
        ts  = entry["timestamp"][:19].replace("T", " ")
        rs  = entry.get("result_summary", {})
        mtr = rs.get("total_mtr")
        eff = rs.get("avg_efficiency")
        rows.append({
            "#":         i,
            "Timestamp": ts,
            "Label":     entry.get("label", "—")[:55],
            "Size":      rs.get("size", "—"),
            "MTR/set":   round(mtr, 4) if isinstance(mtr, (int, float)) else None,
            "Eff%":      round(eff * 100, 2) if isinstance(eff, (int, float)) else None,
            "SKUs":      rs.get("sku_count"),
            "Warnings":  len(rs.get("warnings", [])),
            "run_id":    entry["run_id"],
        })

    df_disp = pd.DataFrame(rows)

    def hl_hist(row):
        if row.get("Warnings", 0):
            return ["background-color:#fffbeb" if c == "Warnings" else "" for c in row.index]
        return [""] * len(row)

    st.dataframe(
        df_disp[["#", "Timestamp", "Label", "Size", "MTR/set", "Eff%", "SKUs", "Warnings"]]
        .style.apply(hl_hist, axis=1),
        hide_index=True,
        width="stretch",
        column_config={
            "MTR/set": st.column_config.NumberColumn("MTR/set", format="%.4f m"),
            "Eff%":    st.column_config.NumberColumn("Eff%",    format="%.2f%%"),
        },
    )

    # ── Detail view ──────────────────────────────────────────────────────
    st.markdown("<div class='section-hdr'>View Run Details</div>", unsafe_allow_html=True)

    # Check if sidebar triggered a view
    view_id = ss.pop("_view_run", None) if "_view_run" in ss else None

    run_opts  = ["— select a run —"] + [
        f"#{r['#']}  {r['Timestamp']}  {r['Label'][:40]}" for r in rows
    ]
    sel_run = st.selectbox(
        "Select run", run_opts,
        index=0,
        key="_hist_detail_sel",
    )

    target_id = view_id
    if sel_run != "— select a run —" and not target_id:
        idx       = run_opts.index(sel_run) - 1
        target_id = rows[idx]["run_id"]

    if target_id:
        run_data = load_run(target_id)
        if run_data:
            with st.expander(
                f"Run: {run_data.get('label','—')}  ({run_data['timestamp'][:19]})",
                expanded=True,
            ):
                result = run_data.get("result_full")
                if result:
                    render_results(result, sample=None, log_path=None,
                                  inputs=run_data.get("inputs"))
                else:
                    st.json(run_data.get("result_summary", {}))
        else:
            st.error("Could not load run data.")


# ─────────────────────────────────────────────────────────────────────────────
# MAIN
# ─────────────────────────────────────────────────────────────────────────────

def main():
    _init_ss()
    _render_sidebar()

    tab_cfg, tab_res, tab_hist = st.tabs([
        "⚙️  Configure",
        "📊  Results",
        "📜  History",
    ])
    with tab_cfg:
        _render_configure()
    with tab_res:
        _render_results_tab()
    with tab_hist:
        _render_history_tab()


if __name__ == "__main__":
    main()
