"""
Run history persistence for the Cut Planning Streamlit app.

Stores one JSON file per run in run_history/ directory (project root).
"""

import json
from datetime import datetime
from pathlib import Path

HISTORY_DIR = Path(__file__).resolve().parent.parent / "run_history"


def _json_safe(obj):
    """Recursively make an object JSON-serialisable."""
    if isinstance(obj, dict):
        return {k: _json_safe(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_json_safe(v) for v in obj]
    if isinstance(obj, float):
        # Guard against inf / nan which json module rejects
        if obj != obj or obj in (float("inf"), float("-inf")):
            return None
        return obj
    if isinstance(obj, (int, str, bool)) or obj is None:
        return obj
    # Fallback for Path, datetime, etc.
    return str(obj)


def save_run(label: str, inputs: dict, result: dict) -> str:
    """
    Persist a cut plan run to disk.

    Parameters
    ----------
    label  : Human-readable run label.
    inputs : Serialisable kwargs dict passed to plan_cut().
    result : Raw dict returned by plan_cut().

    Returns
    -------
    run_id : Timestamp-based string, e.g. "20260409_143200_123456".
    """
    HISTORY_DIR.mkdir(parents=True, exist_ok=True)

    now    = datetime.now()
    run_id = now.strftime("%Y%m%d_%H%M%S_") + f"{now.microsecond:06d}"

    rec = result.get("recommendation", {})
    rec_r = rec.get("result") or {}

    entry = {
        "run_id":   run_id,
        "timestamp": now.isoformat(),
        "label":     label,
        "inputs":    _json_safe(inputs),
        "result_summary": {
            "size":           result.get("size"),
            "order_qty":      result.get("order_qty"),
            "units":          result.get("units"),
            "total_mtr":      rec_r.get("total_mtr_per_set"),
            "avg_efficiency": rec_r.get("avg_marker_efficiency"),
            "sku_count":      rec_r.get("greige_sku_count"),
            "label":          rec_r.get("label"),
            "source":         rec.get("source"),
            "warnings":       result.get("warnings", []),
        },
        "result_full": _json_safe(result),
    }

    path = HISTORY_DIR / f"run_{run_id}.json"
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(entry, fh, indent=2)

    return run_id


def load_history(limit: int = 50) -> list[dict]:
    """
    Return the most-recent run summaries (without full result) sorted newest-first.

    Each entry contains: run_id, timestamp, label, result_summary.
    """
    if not HISTORY_DIR.exists():
        return []

    files = sorted(HISTORY_DIR.glob("run_*.json"), reverse=True)[:limit]
    entries: list[dict] = []
    for f in files:
        try:
            with open(f, encoding="utf-8") as fh:
                data = json.load(fh)
            entries.append({
                "run_id":         data["run_id"],
                "timestamp":      data["timestamp"],
                "label":          data.get("label", "—"),
                "result_summary": data.get("result_summary", {}),
            })
        except Exception:
            pass
    return entries


def load_run(run_id: str) -> dict | None:
    """Load the full entry for a given run_id, or None if not found."""
    path = HISTORY_DIR / f"run_{run_id}.json"
    if not path.exists():
        return None
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return None
