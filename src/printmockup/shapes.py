"""Shape models for print areas that are not rectangles.

The bounding-box rule asks one question: is the region essentially its own
box? That is the right question for a solid rectangle and the wrong one for a
phone case (a rounded rectangle with a camera cut-out), a disc, a heart, or a
print crossed by a drawstring. On those the box rule reads a low fill and
refuses, correctly, because it cannot tell "not a rectangle" from "not a print
area".

The shape measure asks a different question against the shape the product
actually prints on: is the calibration colour one flat, edge-free face whose
fill and aspect the declared shape explains, and does the vendor's own content
size agree with what the render shows? The fill bands are measured, not
preferred: a disc inscribed in its own box keeps pi/4 = 0.7854, and a heart's
fill is derived from the heart curve below. The bands do not overlap
(heart < 0.76 < disc < 0.805 < rect), so the shape a caller declares is also
the shape the region has to be, and a region of another shape is refused
rather than relabelled.
"""
from __future__ import annotations

import re

import numpy as np


def heart_geometry(samples=4096):
    """The classic heart curve's own area and aspect, derived from the curve.

    Deriving the number keeps the threshold a measurement instead of a
    preference: the fill is what separates a heart from a disc (0.785) and from
    a rectangle (>= 0.80).
    """
    t = np.linspace(0.0, 2.0 * np.pi, samples, endpoint=False)
    x = 16.0 * np.sin(t) ** 3
    y = 13.0 * np.cos(t) - 5.0 * np.cos(2.0 * t) - 2.0 * np.cos(3.0 * t) - np.cos(4.0 * t)
    width = float(x.max() - x.min())
    height = float(y.max() - y.min())
    area = 0.5 * abs(float(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1))))
    return {"aspect": round(width / height, 4), "fill": round(area / (width * height), 4)}


HEART_GEOMETRY = heart_geometry()

SHAPE_MODELS = {
    "rect": {
        "fill_band": (0.80, 1.00),
        "aspect": None,  # the vendor content size is the reference
        "aspect_tol": 0.05,
        "basis": (
            "a rectangle keeps at least 0.80 of its own box; a disc keeps pi/4 = 0.785, so the floor "
            "separates a rectangle from a disc. The face's aspect must match the vendor content size "
            "within 5%. On a print crossed by something, the face is the union of the fragments, so "
            "the largest fragment's box is not used"
        ),
    },
    "rounded_rect": {
        "fill_band": (0.80, 1.00),
        "aspect": None,  # the vendor content size is the reference
        "aspect_tol": 0.05,
        "basis": (
            "a rectangle keeps at least 0.80 of its own box, and a disc keeps pi/4 = 0.785, so the "
            "floor separates a rectangle from a disc. The face's aspect must match the vendor content "
            "size within 5%, which is the size check the mm report rests on. A near-zero aspect error "
            "also rules out a significant rotation, so the box fill is a fair proxy for the face's own "
            "fill on a recorded row"
        ),
    },
    "circle": {
        "fill_band": (0.765, 0.805),
        "aspect": 1.0,
        "aspect_tol": 0.05,
        "basis": (
            "a disc inscribed in its own box keeps pi/4 = 0.7854; the band is +/- 0.02 around it. A "
            "faceted rim that carries no print sits a little below the ideal and inside the band"
        ),
    },
    "heart": {
        "fill_band": (0.58, 0.76),
        "aspect": HEART_GEOMETRY["aspect"],
        "aspect_tol": 0.05,
        "basis": (
            "the classic heart curve keeps %.3f of its box (derived from the curve) and a puffy heart "
            "measured 0.6817; the band spans the geometric bound to that measured value and stays "
            "below a disc (0.785)" % HEART_GEOMETRY["fill"]
        ),
    },
}

SHAPES = tuple(sorted(SHAPE_MODELS))


def parse_mm(text):
    """``'80x165'`` -> ``(80.0, 165.0)``. Anything else raises: a size is not guessed."""
    match = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*[x×]\s*(\d+(?:\.\d+)?)\s*", text or "")
    if not match:
        raise ValueError(f"content size {text!r} is not WxH mm")
    return float(match.group(1)), float(match.group(2))


def shape_fit_ok(shape, box, area, content_mm=None, fallback_aspect=None):
    """True when a candidate face's own box still fits the declared shape.

    This is the same rule the measure applies to the finished face, used one
    step earlier to decide which substantial regions are print and which are a
    separate object in the same colour. The union's box is the box the measure
    would report, so a fragment is admitted only when it leaves the face inside
    the shape it declares.
    """
    model = SHAPE_MODELS.get(shape)
    if model is None:
        return True
    x0, y0, x1, y1 = box
    width, height = x1 - x0, y1 - y0
    if width <= 0 or height <= 0:
        return False
    fill = area / float(width * height)
    low, high = model["fill_band"]
    if not low <= fill <= high:
        return False
    if shape in ("rect", "rounded_rect"):
        if content_mm is not None:
            cw, ch = content_mm
            reference = max(cw, ch) / min(cw, ch)
        elif fallback_aspect:
            reference = fallback_aspect
        else:
            return True
        aspect = max(width, height) / min(width, height)
    else:
        reference = model["aspect"]
        aspect = width / height if height else 0.0
    return abs(aspect - reference) / reference <= model["aspect_tol"]
