"""
Cut Plan Logger — Setup and helpers for detailed calculation logging.

Usage
-----
Import and call setup_logging() once before running computations:

    from src.cut_plan.cut_logger import setup_logging
    log_path = setup_logging()          # → logs/cut_plan_YYYYMMDD_HHMMSS.log
    log_path = setup_logging("my_run")  # → logs/my_run.log
    log_path = setup_logging(console=True)  # also print to terminal

By default all engine output is silent (NullHandler). Log files are only
created after setup_logging() is called.
"""

import logging
import os
from datetime import datetime
from pathlib import Path

# ── Central logger ────────────────────────────────────────────────────────
LOG = logging.getLogger("cut_plan")
LOG.setLevel(logging.DEBUG)
LOG.addHandler(logging.NullHandler())   # silent until setup_logging() called
LOG.propagate = False                   # don't bubble up to root logger

# ── Formatting constants ──────────────────────────────────────────────────
SEP  = "=" * 80
BAR  = "─" * 60
TICK = "✓"
CROSS = "✗"


def setup_logging(
    name: str | None = None,
    log_dir: str | Path | None = None,
    console: bool = False,
    level: int = logging.DEBUG,
) -> Path:
    """
    Enable cut plan logging to a file (and optionally the console).

    Parameters
    ----------
    name : str | None
        Base name for the log file (without extension).
        Defaults to 'cut_plan_YYYYMMDD_HHMMSS'.
    log_dir : str | Path | None
        Directory for log files. Defaults to 'logs/' in the project root.
    console : bool
        If True, also write to stdout.
    level : int
        Logging level. Default: logging.DEBUG (most verbose).

    Returns
    -------
    Path
        Absolute path to the log file created.
    """
    # Determine log directory
    if log_dir is None:
        # Project root = 3 levels up: src/cut_plan/ → src/ → project_root/
        log_dir = Path(__file__).resolve().parent.parent.parent / "logs"
    log_dir = Path(log_dir)
    log_dir.mkdir(parents=True, exist_ok=True)

    # Determine log file name
    if name is None:
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        name = f"cut_plan_{ts}"
    if not name.endswith(".log"):
        name = name + ".log"
    log_path = log_dir / name

    # Remove any existing non-Null handlers (avoid duplicate logs on re-init)
    for h in LOG.handlers[:]:
        if not isinstance(h, logging.NullHandler):
            LOG.removeHandler(h)

    # File handler — plain message format (we do our own formatting)
    fh = logging.FileHandler(log_path, mode="a", encoding="utf-8")
    fh.setLevel(level)
    fh.setFormatter(logging.Formatter("%(message)s"))
    LOG.addHandler(fh)
    LOG.setLevel(level)

    if console:
        ch = logging.StreamHandler()
        ch.setLevel(level)
        ch.setFormatter(logging.Formatter("%(message)s"))
        LOG.addHandler(ch)

    LOG.debug(SEP)
    LOG.debug("CUT PLAN LOGGER — session started %s", datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    LOG.debug("Log file: %s", log_path)
    LOG.debug(SEP)

    return log_path


def is_enabled() -> bool:
    """Return True if any non-Null file/stream handler is active."""
    return any(not isinstance(h, logging.NullHandler) for h in LOG.handlers)


# ── Formatting helpers (used by engine modules) ───────────────────────────

def _fmt(value, unit: str = "") -> str:
    """Format a numeric value: 4 decimals for floats, plain for others."""
    if isinstance(value, float):
        return f"{value:.6f}{unit}"
    if value is None:
        return "n/a"
    return str(value)


def _pct(value: float) -> str:
    """Format a 0–1 fraction as percentage."""
    return f"{value * 100:.4f}%"


def _eq(lhs: str, formula: str, result, unit: str = "") -> str:
    """
    Return a two-line formatted equation:
      lhs = formula
          = result
    """
    indent = "  " + " " * len(lhs)
    return f"  {lhs} = {formula}\n{indent}= {_fmt(result, unit)}"
