"""The shape-aware measure and the falsification.

The bounding-box rule cannot measure a print area that is not a solid
rectangle. This module fits the declared printable face instead: it selects the
face from the calibration colour, fits the shape, and checks the fill and
aspect the shape allows against the vendor's own content size. A face the
declared shape cannot explain is refused; nothing is rounded up.

A mockup can carry a second object in the same colour as the print (a side view
of the same case, a hanging string). Those objects are excluded by the shape
fit, not by the colour mask: a fragment is admitted only while the union still
keeps the declared shape's fill and aspect.
"""
from __future__ import annotations

import cv2
import numpy as np

from .colour import colour_mask
from .regions import (
    AMBIGUOUS,
    MEASURED,
    NO_REGION,
    bbox,
    components,
    flat_sigma,
    frame_size,
    largest_region,
    region_boxes,
)
from .shapes import SHAPE_MODELS, shape_fit_ok


def _face_mask(mask, shape=None, content_mm=None):
    """The printable face's pixels: the largest region plus only the fragments
    the declared shape's fit admits.

    A calibration render is one solid colour filling the print area, so the
    largest region is the bulk of the print. On a split print the fragments are
    one face; on a faceted disc or heart the fragments are print too. But a
    second object in the same colour would pull the box out, so the face is the
    greatest-area union of substantial regions that still fits the declared
    shape's fill and aspect rule. A fragment that pushes the union outside its
    shape band is a separate object and stays out. Specks below 1% of the
    largest region are anti-aliasing and stay out. With no declared shape the
    largest region is the face.
    """
    labels, stats = components(mask)
    if stats.shape[0] <= 1:
        return None, stats, 0
    best = largest_region(stats)
    largest = int(stats[best][4])
    candidates = [
        i
        for i in range(1, stats.shape[0])
        if i != best and int(stats[i][4]) >= 0.01 * largest
    ]
    if shape is None or not candidates:
        return labels == best, stats, best
    _, _, bw, bh = (int(v) for v in stats[best][:4])
    fallback_aspect = (max(bw, bh) / min(bw, bh)) if min(bw, bh) else None
    regions = [best] + candidates
    boxes = region_boxes(stats)
    areas = {i: int(stats[i][4]) for i in regions}
    # Substantial fragments are few (a split print has two or three). Beyond
    # the cap, keep the largest region only rather than guess: the measure will
    # then say why the shape does not explain it.
    if len(candidates) > 12:
        return labels == best, stats, best
    chosen = [best]
    best_area = 0
    for bits in range(1 << len(candidates)):
        subset = [best] + [candidates[k] for k in range(len(candidates)) if bits >> k & 1]
        box = (
            min(boxes[i][0] for i in subset),
            min(boxes[i][1] for i in subset),
            max(boxes[i][2] for i in subset),
            max(boxes[i][3] for i in subset),
        )
        area = sum(areas[i] for i in subset)
        if shape_fit_ok(shape, box, area, content_mm, fallback_aspect) and area > best_area:
            best_area, chosen = area, subset
    face = np.zeros(labels.shape, dtype=bool)
    for i in chosen:
        face |= labels == i
    return face, stats, best


def _common_gates(img, face, box, cfg):
    """The gates both measures share: edge-free, flat, above the area floor."""
    x0, y0, x1, y1 = box
    reasons = []
    touches = (
        x0 <= cfg["edge_margin_px"]
        or y0 <= cfg["edge_margin_px"]
        or x1 >= img.shape[1] - cfg["edge_margin_px"]
        or y1 >= img.shape[0] - cfg["edge_margin_px"]
    )
    sigma = flat_sigma(img, face, cfg["flat_window_px"])
    if touches:
        reasons.append(
            f"the face reaches within {cfg['edge_margin_px']}px of the frame edge (the render is "
            f"clipped, so the box is a lower bound)"
        )
    if sigma > cfg["flat_sigma_max"]:
        reasons.append(
            f"inside-face local sigma {sigma:.1f} is above {cfg['flat_sigma_max']:.1f} (the region "
            f"is not a flat printed solid)"
        )
    return reasons, sigma, bool(touches)


def _fill_verdict(shape, fill, aspect, content_mm, reasons, fit):
    """The one rule: the declared shape's fill band and aspect reference must
    explain the region."""
    model = SHAPE_MODELS[shape]
    low, high = model["fill_band"]
    fit["fill"] = round(fill, 4)
    fit["fill_band"] = [low, high]
    fit["aspect"] = round(aspect, 4)
    if not low <= fill <= high:
        where = "bounding box" if str(fit.get("fill_basis", "")).startswith("bounding") else "own rect"
        reasons.append(
            f"the face keeps {fill:.3f} of its {where}, outside the {low:.2f}-{high:.2f} band the "
            f"{shape} declares (a {shape} face cannot be that empty or that full)"
        )
    if shape in ("rect", "rounded_rect"):
        if content_mm is None:
            reasons.append("no vendor content size was given, so the face's mm size cannot be checked")
        else:
            cw, ch = content_mm
            content_aspect = max(cw, ch) / min(cw, ch)
            aspect_error = abs(aspect - content_aspect) / content_aspect
            fit["content_mm"] = [cw, ch]
            fit["content_aspect"] = round(content_aspect, 4)
            fit["aspect_error"] = round(aspect_error, 4)
            if aspect_error > model["aspect_tol"]:
                reasons.append(
                    f"the face's aspect {aspect:.3f} is {aspect_error:.1%} away from the vendor "
                    f"content aspect {content_aspect:.3f} (over {model['aspect_tol']:.0%})"
                )
    else:
        reference = model["aspect"]
        aspect_error = abs(aspect - reference) / reference
        fit["aspect_reference"] = reference
        fit["aspect_error"] = round(aspect_error, 4)
        if aspect_error > model["aspect_tol"]:
            reasons.append(
                f"the face's aspect {aspect:.3f} is {aspect_error:.1%} away from the {shape} "
                f"reference {reference:.3f} (over {model['aspect_tol']:.0%})"
            )
    return reasons


def fit_face(img, colour_hex, cfg, shape, content_mm=None):
    """Fit the declared printable face to the calibration colour and report the
    rectangle it explains.

    ``content_mm`` is the vendor's own content size for the product, not a
    print-area table: the mm report is the vendor's number, checked against the
    render's aspect.
    """
    model = SHAPE_MODELS.get(shape)
    if model is None:
        raise ValueError(f"unknown shape {shape!r}")
    frame = frame_size(img)
    mask = colour_mask(img, colour_hex, cfg["colour_tol"])
    face, stats, best = _face_mask(mask, shape, content_mm)
    if face is None:
        return {
            "state": NO_REGION,
            "reason": "no calibration-colour region in the render",
            "region_px": 0,
            "regions_found": 0,
            "frame": frame,
        }
    area = int(face.sum())
    if area < cfg["min_area_px"]:
        return {
            "state": NO_REGION,
            "reason": f"the face is {area}px, below the {cfg['min_area_px']}px floor",
            "region_px": area,
            "regions_found": int(stats.shape[0] - 1),
            "frame": frame,
        }
    box = bbox(face)
    x0, y0, x1, y1 = box
    width, height = x1 - x0, y1 - y0
    fill = area / float(width * height)
    fit = {
        "shape": shape,
        "bbox_px": list(box),
        "region_px": area,
        "regions_found": int(stats.shape[0] - 1),
        "largest_region_px": int(stats[best][4]),
        "fill_basis": "bounding box (the face's own rect was not measured)",
    }
    reasons, sigma, touches = _common_gates(img, face, box, cfg)
    aspect = width / height if height else 0.0

    if shape == "rounded_rect":
        points = cv2.findNonZero(face.astype(np.uint8))
        (cx, cy), (rw, rh), angle = cv2.minAreaRect(points)
        rw, rh = float(rw), float(rh)
        long_side, short_side = max(rw, rh), min(rw, rh)
        oriented_fill = area / (rw * rh) if rw * rh > 0 else 0.0
        oriented_aspect = long_side / short_side if short_side > 0 else 0.0
        fit.update(
            {
                "oriented_rect_px": [round(cx, 1), round(cy, 1), round(rw, 1), round(rh, 1), round(angle, 2)],
                "oriented_fill": round(oriented_fill, 4),
                "oriented_aspect": round(oriented_aspect, 4),
                "fill_basis": "the face's own (min-area) rect",
            }
        )
        # Measure the non-print area rather than assuming what it is: the part
        # of the face's own rect that carries no print is split into corner
        # rounding (the corners of that rect) and cut-outs (everything else,
        # e.g. a camera hole). Both are reported; neither is guessed.
        ideal = np.zeros(face.shape, np.uint8)
        corners = cv2.boxPoints(((cx, cy), (rw, rh), angle))
        cv2.fillPoly(ideal, [corners.astype(np.int32)], 1)
        missing = ideal.astype(bool) & (~face)
        near = np.zeros(face.shape, np.uint8)
        window = max(3, int(0.25 * short_side))
        for px, py in corners:
            cv2.rectangle(
                near,
                (int(round(px)) - window, int(round(py)) - window),
                (int(round(px)) + window, int(round(py)) + window),
                1,
                -1,
            )
        corner_missing = int((missing & near.astype(bool)).sum())
        cutout = missing & (~near.astype(bool))
        fit.update(
            {
                "missing_px": int(missing.sum()),
                "corner_missing_px": corner_missing,
                "cutout_px": int(cutout.sum()),
            }
        )
        if corner_missing:
            fit["corner_radius_px"] = round(
                float(np.sqrt(corner_missing / (4.0 * (1.0 - np.pi / 4.0)))), 1
            )
        if fit["cutout_px"]:
            cutout_labels, cutout_stats = components(cutout.astype(np.uint8))
            if cutout_stats.shape[0] > 1:
                index = largest_region(cutout_stats)
                bx, by, bw, bh, _ = (int(v) for v in cutout_stats[index])
                fit["cutout_bbox_px"] = [bx, by, bx + bw, by + bh]
        reasons = _fill_verdict(shape, oriented_fill, oriented_aspect, content_mm, reasons, fit)
    elif shape == "rect":
        # A rect face is measured on its box: the face's own rect is the
        # axis-aligned box once the fragments are unioned, and a rotation is
        # ruled out by the aspect check against the vendor size. The aspect is
        # stated long-side over short-side, the same convention the vendor size
        # uses.
        reasons = _fill_verdict(shape, fill, max(width, height) / min(width, height), content_mm, reasons, fit)
    else:
        if shape == "circle":
            fit["radius_px"] = round((width + height) / 4.0, 1)
            fit["centre_px"] = [round((x0 + x1) / 2.0, 1), round((y0 + y1) / 2.0, 1)]
        reasons = _fill_verdict(shape, fill, aspect, content_mm, reasons, fit)

    state = MEASURED if not reasons else AMBIGUOUS
    return {
        "state": state,
        "reason": "; ".join(reasons),
        "frame": frame,
        "rect_px": list(box),
        "region_px": area,
        "solidity": round(fill, 4),
        "flat_sigma": round(sigma, 1),
        "touches_frame_edge": touches,
        "regions_found": int(stats.shape[0] - 1),
        "colour_tol": cfg["colour_tol"],
        "shape": shape,
        "fit": fit,
    }


def verify_claim_pixels(img, colour_hex, cfg, shape, claim_px, content_mm=None):
    """The falsification on a render: does the claimed rectangle actually
    explain the printed region?

    A claim smaller than the printed region leaves printed pixels outside it; a
    claim so large that the face's fill drops below the shape's band overstates
    the face. Both directions fail: a measure that can only say yes is not a
    check. The face is selected by the same shape fit the measurement uses, so
    a same-colour side view is not mistaken for print here either.
    """
    if shape not in SHAPE_MODELS:
        raise ValueError(f"unknown shape {shape!r}")
    face, _, _ = _face_mask(colour_mask(img, colour_hex, cfg["colour_tol"]), shape, content_mm)
    if face is None:
        return {"status": "FAIL", "reason": "no region to verify the claim against", "coverage": None}
    x0, y0, x1, y1 = (float(v) for v in claim_px)
    claimed = np.zeros(face.shape, np.uint8)
    cv2.rectangle(
        claimed, (int(round(x0)), int(round(y0))), (int(round(x1)), int(round(y1))), 1, -1
    )
    claimed = claimed.astype(bool)
    area = int(face.sum())
    outside = int((face & (~claimed)).sum())
    coverage = 1.0 - outside / area
    claimed_area = max(1.0, (x1 - x0) * (y1 - y0))
    claimed_fill = area / claimed_area
    low, high = SHAPE_MODELS[shape]["fill_band"]
    reasons = []
    if coverage < 0.995:
        reasons.append(
            f"{outside}px of the printed region fall outside the claim (coverage {coverage:.3f})"
        )
    if claimed_fill > high:
        reasons.append(
            f"the claim is smaller than the printed region: the region's area is "
            f"{claimed_fill:.3f} times the claim's area, so the claim cannot contain it "
            f"(the {shape} band is {low:.2f}-{high:.2f})"
        )
    elif claimed_fill < low:
        reasons.append(
            f"the claim is larger than the printed region: the region keeps only "
            f"{claimed_fill:.3f} of the claim's area, below the {low:.2f} floor the "
            f"{shape} declares (the claim overstates the face)"
        )
    return {
        "status": "FAIL" if reasons else "PASS",
        "reason": "; ".join(reasons),
        "coverage": round(coverage, 4),
        "claimed_fill": round(claimed_fill, 4),
        "claim_px": [round(v, 1) for v in (x0, y0, x1, y1)],
        "region_px": area,
    }


def verify_claim_recorded(row, claim_mm, shape, content_mm):
    """The falsification on a recorded row: the row's own measured region is the
    evidence, so the pixels are not re-read.

    The claim must contain the measured region's box (any smaller claim leaves
    printed pixels outside it), and its area must keep the face's fill inside
    the shape's band (any larger claim overstates the face). The px-per-mm scale
    is the vendor content size against the measured box.
    """
    if shape not in SHAPE_MODELS:
        raise ValueError(f"unknown shape {shape!r}")
    rect = row.get("rect_px")
    area = int((row.get("measured") or {}).get("region_px") or 0)
    if not rect or not area or content_mm is None:
        return {
            "status": "FAIL",
            "reason": "the row has no measured region or no content size to verify against",
            "coverage": None,
        }
    x0, y0, x1, y1 = (float(v) for v in rect)
    box_width, box_height = x1 - x0, y1 - y0
    cw, ch = content_mm
    ppm_x, ppm_y = box_width / cw, box_height / ch
    claim_w, claim_h = claim_mm
    cx0, cy0 = x0, y0
    cx1, cy1 = x0 + claim_w * ppm_x, y0 + claim_h * ppm_y
    shortfall_mm = {
        "left": round(max(0.0, x0 - cx0) / ppm_x, 2),
        "top": round(max(0.0, y0 - cy0) / ppm_y, 2),
        "right": round(max(0.0, x1 - cx1) / ppm_x, 2),
        "bottom": round(max(0.0, y1 - cy1) / ppm_y, 2),
    }
    claimed_area = max(1.0, (cx1 - cx0) * (cy1 - cy0))
    claimed_fill = area / claimed_area
    low, high = SHAPE_MODELS[shape]["fill_band"]
    reasons = []
    worst = max(shortfall_mm.values())
    if worst > 0.5:
        reasons.append(
            f"the claim is {worst:.1f} mm short of the measured region on one side "
            f"({shortfall_mm}); the printed pixels are outside it"
        )
    if claimed_fill > high:
        reasons.append(
            f"the claim is smaller than the printed region: the region's area is "
            f"{claimed_fill:.3f} times the claim's area, so the claim cannot contain it "
            f"(the {shape} band is {low:.2f}-{high:.2f})"
        )
    elif claimed_fill < low:
        reasons.append(
            f"the claim is larger than the printed region: the region keeps only "
            f"{claimed_fill:.3f} of the claim's area, below the {low:.2f} floor the "
            f"{shape} declares (the claim overstates the face)"
        )
    return {
        "status": "FAIL" if reasons else "PASS",
        "reason": "; ".join(reasons),
        "coverage": round(min(1.0, claimed_fill), 4),
        "claimed_fill": round(claimed_fill, 4),
        "shortfall_mm": shortfall_mm,
        "claim_px": [round(v, 1) for v in (cx0, cy0, cx1, cy1)],
        "px_per_mm": [round(ppm_x, 4), round(ppm_y, 4)],
        "region_px": area,
    }
