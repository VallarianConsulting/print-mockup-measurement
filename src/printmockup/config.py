"""Runtime configuration.

Thresholds are defaults, not secrets. Each one can be overridden by an
environment variable (documented in ``.env.example``) so a measurement can be
reproduced without editing code. A value passed on the command line wins over
both.
"""
from __future__ import annotations

import os

#: The measure's defaults. They are copied per run, never mutated in place.
DEFAULTS = {
    "colour_tol": 22.0,
    "min_area_px": 4000,
    "solidity_min": 0.90,
    "flat_sigma_max": 12.0,
    "edge_margin_px": 6,
    "flat_window_px": 9,
}

#: Environment variable per setting.
ENV_VARS = {
    "colour_tol": "PM_COLOUR_TOL",
    "min_area_px": "PM_MIN_AREA_PX",
    "solidity_min": "PM_SOLIDITY_MIN",
    "flat_sigma_max": "PM_FLAT_SIGMA_MAX",
    "edge_margin_px": "PM_EDGE_MARGIN_PX",
    "flat_window_px": "PM_FLAT_WINDOW_PX",
    "calibration_colour": "PM_CALIBRATION_COLOUR",
    "table_path": "PM_TABLE_PATH",
}

#: Settings that are not thresholds.
OTHER = {
    "calibration_colour": "#ff0000",
    "table_path": "./mockup-print-measurements.json",
}

_INT = {"min_area_px", "edge_margin_px", "flat_window_px"}
_FLOAT = {"colour_tol", "solidity_min", "flat_sigma_max"}


def _coerce(name, raw):
    try:
        if name in _INT:
            return int(float(raw))
        if name in _FLOAT:
            return float(raw)
    except ValueError as exc:
        raise ValueError(f"{ENV_VARS[name]} must be a number, got {raw!r}") from exc
    return raw


def load(overrides=None):
    """The settings for one run: defaults, then environment, then explicit overrides.

    A fresh dict is returned so a run with overrides cannot change what the next
    run in the same process assumes.
    """
    out = dict(DEFAULTS)
    out.update(OTHER)
    for name, var in ENV_VARS.items():
        raw = os.environ.get(var)
        if raw is not None and raw.strip() != "":
            out[name] = _coerce(name, raw.strip())
    for name, value in (overrides or {}).items():
        if value is not None:
            out[name] = value
    return out


def thresholds(cfg):
    """Only the numeric thresholds, for recording on a row."""
    return {name: cfg[name] for name in DEFAULTS}
