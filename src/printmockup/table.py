"""The measurement table: one row per product view, keyed and attributed.

A row carries every number the render produced, plus the render it came from,
the date, the tool and the thresholds used, so a measurement can always be
traced back to the render that produced it.

The key is the product name plus the view, not a product handle: the rectangle
belongs to the mockup scene, and a rectangle recorded against a handle would be
read as a property of the product.
"""
from __future__ import annotations

import datetime
import json
import os

TOOL_VERSION = "printmockup/1.0.0"
SHAPE_MEASURE_VERSION = "printmockup-shape/1.0.0"

NOTE = (
    "print rectangles measured from calibration renders, never from a print-area table; "
    "a row marked unusable is a refusal, not a guess"
)


def key_of(row):
    return f"{row['name']}::{row['view']}"


def read_table(path):
    """A missing table is an empty table with its note, not an error.

    The first run has no measurements; the note keeps a later reader from
    treating an empty table as a table that was checked.
    """
    if not os.path.exists(path):
        return {"tool": TOOL_VERSION, "note": NOTE, "rows": []}
    with open(path) as handle:
        table = json.load(handle)
    if "rows" not in table:
        raise ValueError(f"{path} is not a measurement table (no rows list)")
    return table


def build_row(record, meas, cfg, measured_on):
    """One table row. Every number in it comes from the render, and the render
    is named."""
    row = {
        "name": record["name"],
        "view": record["view"],
        "render_id": record.get("render_id"),
        "render_date": record.get("render_date"),
        "print_area": record.get("print_area"),
        "calibration_colour": record.get("colour"),
        "source": record.get("render_path"),
        "state": meas["state"],
        "usable": meas["state"] == "MEASURED",
        "frame_px": meas["frame"],
        "rect_px": meas.get("rect_px"),
        "measured": {
            "region_px": meas["region_px"],
            "solidity": meas.get("solidity"),
            "flat_sigma": meas.get("flat_sigma"),
            "touches_frame_edge": meas.get("touches_frame_edge"),
            "regions_found": meas["regions_found"],
        },
        "tool": TOOL_VERSION,
        "thresholds": {
            name: cfg[name]
            for name in (
                "colour_tol",
                "min_area_px",
                "solidity_min",
                "flat_sigma_max",
                "edge_margin_px",
                "flat_window_px",
            )
        },
        "measured_on": measured_on,
    }
    if meas.get("reason"):
        row["reason"] = meas["reason"]
    return row


def build_shape_row(record, meas, cfg, measured_on, content_mm=None):
    """A shape-aware row: the same attribution as ``build_row``, plus the shape
    and the mm size it explains."""
    row = build_row(record, meas, cfg, measured_on)
    row["shape"] = meas.get("shape")
    row["shape_measure"] = SHAPE_MEASURE_VERSION
    if meas.get("fit"):
        row["fit"] = meas["fit"]
    if content_mm:
        row["content_mm"] = [float(content_mm[0]), float(content_mm[1])]
        if meas["state"] == "MEASURED":
            box = meas["rect_px"]
            ppm = [(box[2] - box[0]) / content_mm[0], (box[3] - box[1]) / content_mm[1]]
            # The rect in mm is the vendor's own content size, checked against
            # the render's aspect. It is a size, not a position, because the
            # mockup's mm origin is not recorded.
            row["rect_mm"] = [float(content_mm[0]), float(content_mm[1])]
            row["rect_mm_basis"] = (
                "the vendor content size for this product, accepted because the render's face "
                "aspect agrees within the shape's tolerance"
            )
            row["px_per_mm"] = [round(ppm[0], 4), round(ppm[1], 4)]
    return row


def write_row(path, row, in_place=False):
    """Read-modify-write on one key.

    A row is never replaced by a guess, and a failed re-measurement never
    destroys a rectangle that was measured: the failed attempt is recorded on
    the row as ``last_attempt``, which is what a reviewer needs to see.

    ``in_place`` keeps an existing row where it is in the table. A re-check of a
    row that already exists must not move it to the end, or a review of the
    change reads as a reordered table rather than a changed verdict.
    """
    table = read_table(path)
    key = key_of(row)
    existing = next((r for r in table["rows"] if key_of(r) == key), None)
    if existing and existing.get("usable") and not row.get("usable"):
        row["last_attempt"] = {
            "state": row["state"],
            "reason": row.get("reason"),
            "render_id": row.get("render_id"),
            "measured": row["measured"],
        }
        row.update(
            {
                "state": existing["state"],
                "usable": True,
                "rect_px": existing["rect_px"],
                "frame_px": existing["frame_px"],
                "render_id": existing.get("render_id"),
                "render_date": existing.get("render_date"),
                "tool": existing.get("tool"),
                "source": existing.get("source"),
            }
        )
        row["note"] = "this run did not measure a usable rectangle; the earlier measured row is kept"
    if in_place and any(key_of(r) == key for r in table["rows"]):
        table["rows"] = [row if key_of(r) == key else r for r in table["rows"]]
    else:
        table["rows"] = [r for r in table["rows"] if key_of(r) != key] + [row]
    table["tool"] = TOOL_VERSION
    with open(path, "w") as handle:
        json.dump(table, handle, indent=2, sort_keys=True)
        handle.write("\n")
    return table


def today():
    return datetime.date.today().isoformat()
