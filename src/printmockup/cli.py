"""Command line entry point.

Exit codes are part of the contract, so a batch run can be scripted and a
refusal cannot be mistaken for a measurement:

    0  MEASURED / claim verified
    1  claim failed
    2  usage or configuration error
    3  AMBIGUOUS (a region exists but cannot be trusted as a rectangle)
    4  NO_REGION (nothing of the calibration colour in the render)
"""
from __future__ import annotations

import argparse
import json
import sys

from . import config
from .colour import normalise_colour
from .fixtures import generate
from .measure import fit_face, verify_claim_pixels, verify_claim_recorded
from .regions import EXIT, load_render, measure_rect
from .shapes import SHAPES, parse_mm
from .table import build_row, build_shape_row, key_of, read_table, today, write_row

THRESHOLD_FLAGS = {
    "colour_tol": ("--colour-tol", float, "CIE-LAB distance that still counts as print"),
    "min_area_px": ("--min-area-px", int, "smallest region that can be a print area"),
    "solidity_min": ("--solidity-min", float, "smallest share of its own box a rectangle may keep"),
    "flat_sigma_max": ("--flat-sigma-max", float, "largest local sigma a flat printed solid may have"),
    "edge_margin_px": ("--edge-margin-px", int, "distance from the frame edge that counts as clipped"),
    "flat_window_px": ("--flat-window-px", int, "window used to measure local flatness"),
}


def _add_threshold_flags(parser):
    for name, (flag, kind, help_text) in THRESHOLD_FLAGS.items():
        parser.add_argument(flag, dest=name, type=kind, help=help_text)


def _cfg_from(args):
    overrides = {name: getattr(args, name, None) for name in THRESHOLD_FLAGS}
    overrides["calibration_colour"] = getattr(args, "colour", None)
    overrides["table_path"] = getattr(args, "table", None)
    return config.load(overrides)


def _refuse(message):
    print(message, file=sys.stderr)
    return 2


def _measure(args, parser):
    cfg = _cfg_from(args)
    try:
        colour = normalise_colour(args.colour or cfg["calibration_colour"])
    except ValueError as exc:
        return _refuse(str(exc))
    try:
        content_mm = parse_mm(args.content_mm) if args.content_mm else None
    except ValueError as exc:
        return _refuse(str(exc))
    if args.shape and args.shape in ("rect", "rounded_rect") and content_mm is None:
        # The mm size cannot be checked without the vendor's own content size,
        # so the measure would refuse anyway; say why before reading pixels.
        print("note: no --content-mm given, so the face's mm size cannot be checked", file=sys.stderr)

    img = load_render(args.render)
    if img is None:
        meas = {
            "state": "NO_REGION",
            "reason": f"render unreadable ({args.render})",
            "region_px": 0,
            "regions_found": 0,
            "frame": None,
        }
    elif args.shape:
        meas = fit_face(img, colour, cfg, args.shape, content_mm)
    else:
        meas = measure_rect(img, colour, cfg)

    record = {
        "name": args.name,
        "view": args.view,
        "render_path": args.render,
        "render_id": args.render_id,
        "render_date": args.render_date,
        "print_area": args.print_area,
        "colour": colour,
    }
    if args.shape:
        row = build_shape_row(record, meas, cfg, today(), content_mm)
    else:
        row = build_row(record, meas, cfg, today())

    if not args.dry_run:
        write_row(cfg["table_path"], row)

    if args.json:
        print(json.dumps({"row": row}, indent=2, sort_keys=True))
    else:
        print(
            f"{key_of(row)}  {row['state']}  rect {row.get('rect_px')}  "
            f"solidity {row['measured'].get('solidity')}  "
            f"flat_sigma {row['measured'].get('flat_sigma')}  "
            f"shape {row.get('shape')}  size_mm {row.get('rect_mm')}  {row.get('reason', '')}"
        )
        if not args.dry_run:
            table = read_table(cfg["table_path"])
            usable = [r for r in table["rows"] if r.get("usable")]
            unusable = [r for r in table["rows"] if not r.get("usable")]
            print(
                f"table {cfg['table_path']}: {len(usable)} usable rows, {len(unusable)} "
                f"unmeasurable rows (a refusal is not a fallback)"
            )
    return EXIT[row["state"]]


def _verify(args, parser):
    cfg = _cfg_from(args)
    try:
        colour = normalise_colour(args.colour or cfg["calibration_colour"])
        content_mm = parse_mm(args.content_mm)
        claim_mm = parse_mm(args.claim_mm)
    except ValueError as exc:
        return _refuse(str(exc))

    if args.row:
        table = read_table(cfg["table_path"])
        row = next((r for r in table["rows"] if key_of(r) == args.row), None)
        if row is None:
            return _refuse(f"no row {args.row} in {cfg['table_path']}")
        shape = row.get("shape")
        if shape is None or row.get("content_mm") is None:
            return _refuse(f"row {args.row} declares no shape or content size")
        result = verify_claim_recorded(row, claim_mm, shape, row["content_mm"])
    else:
        if args.shape not in SHAPES:
            return _refuse(f"--render verification needs --shape (one of {', '.join(SHAPES)})")
        img = load_render(args.render)
        if img is None:
            return _refuse(f"render unreadable ({args.render})")
        face = fit_face(img, colour, cfg, args.shape, content_mm)
        if face["state"] == "NO_REGION":
            result = {"status": "FAIL", "reason": face["reason"], "coverage": None}
        else:
            x0, y0, x1, y1 = face["rect_px"]
            ppm_x = (x1 - x0) / content_mm[0]
            ppm_y = (y1 - y0) / content_mm[1]
            claim_px = [x0, y0, x0 + claim_mm[0] * ppm_x, y0 + claim_mm[1] * ppm_y]
            result = verify_claim_pixels(img, colour, cfg, args.shape, claim_px, content_mm)

    print(f"verify {args.claim_mm} mm -> {result['status']} {result.get('reason') or ''}".rstrip())
    print(json.dumps(result, sort_keys=True))
    return 0 if result["status"] == "PASS" else 1


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="mockup-measure",
        description="Measure where a print area actually lands in a mockup render, or refuse.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    measure = sub.add_parser("measure", help="measure one calibration render")
    measure.add_argument("--render", required=True, help="path to the calibration render")
    measure.add_argument("--name", required=True, help="the product or scene this render is")
    measure.add_argument("--view", required=True, help="the mockup view/angle this render is")
    measure.add_argument("--render-id", help="the render's own id, if it has one")
    measure.add_argument("--render-date", help="the date the render was produced")
    measure.add_argument("--print-area", help="the print area name the render targeted")
    measure.add_argument("--colour", help="calibration colour, '#rrggbb' or 'rrggbb'")
    measure.add_argument("--shape", choices=SHAPES, help="fit this printable face instead of the box rule")
    measure.add_argument("--content-mm", help="the vendor's content size for the product, WxH mm")
    measure.add_argument("--table", help="measurement table path")
    measure.add_argument("--dry-run", action="store_true", help="measure and print, do not write a row")
    measure.add_argument("--json", action="store_true", help="print the row as JSON")
    _add_threshold_flags(measure)
    measure.set_defaults(handler=_measure)

    verify = sub.add_parser("verify", help="falsify a claimed print size")
    verify.add_argument("--render", help="path to the calibration render")
    verify.add_argument("--row", help="verify against a recorded row key (name::view) instead")
    verify.add_argument("--shape", choices=SHAPES)
    verify.add_argument("--content-mm", required=True, help="the vendor's content size, WxH mm")
    verify.add_argument("--claim-mm", required=True, help="the claimed print size to falsify, WxH mm")
    verify.add_argument("--colour", help="calibration colour, '#rrggbb' or 'rrggbb'")
    verify.add_argument("--table", help="measurement table path")
    _add_threshold_flags(verify)
    verify.set_defaults(handler=_verify)

    fixtures = sub.add_parser("fixtures", help="draw the synthetic calibration renders")
    fixtures.add_argument("--out", default=".renders", help="directory to write the renders into")

    args = parser.parse_args(argv)
    if args.command == "fixtures":
        truth = generate(args.out)
        for name in sorted(truth):
            print(f"  {name}: {truth[name]['path']}")
        return 0
    return args.handler(args, parser)


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
