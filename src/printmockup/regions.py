"""Turning a calibration render into regions and numbers.

The render is read as data. Nothing here looks at the picture; every number is
computed from pixels, so a measurement can be reproduced and argued with.
"""
from __future__ import annotations

import cv2
import numpy as np

from .colour import colour_mask

#: A region that exists but cannot be trusted as a rectangle.
AMBIGUOUS = "AMBIGUOUS"
#: A usable print rectangle.
MEASURED = "MEASURED"
#: Nothing of the calibration colour in the render.
NO_REGION = "NO_REGION"

#: Process exit code per state, so a batch run can be scripted.
EXIT = {MEASURED: 0, AMBIGUOUS: 3, NO_REGION: 4}


def load_render(path):
    """The render as a BGR array, or ``None`` when it cannot be read.

    An undecodable render is NO_REGION, never a rectangle.
    """
    img = cv2.imread(path, cv2.IMREAD_COLOR)
    if img is None or img.ndim != 3 or img.shape[0] < 8 or img.shape[1] < 8:
        return None
    return img


def components(mask):
    """``(labels, stats)`` from ``connectedComponentsWithStats``.

    OpenCV 4.x returns four values and 5.x returns three; reading the tuple the
    other way round turns the label image into ``stats`` and the measurement
    becomes nonsense. Guarded, not guessed.
    """
    result = cv2.connectedComponentsWithStats(mask, connectivity=8)
    if len(result) == 4:
        return result[1], result[2]
    return result[0], result[1]


def bbox(mask_bool):
    """``(x0, y0, x1, y1)`` of a boolean mask, or ``None`` when it is empty."""
    ys, xs = np.nonzero(mask_bool)
    if len(xs) == 0:
        return None
    return int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1


def flat_sigma(img, region, window_px):
    """Mean local standard deviation inside the region.

    A printed solid is flat. A shaded surface, a photographic texture or a
    gradient is not, and its box is not a trustworthy print area.
    """
    luma = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32)
    mean = cv2.blur(luma, (window_px, window_px))
    mean_sq = cv2.blur(luma * luma, (window_px, window_px))
    sigma = np.sqrt(np.maximum(mean_sq - mean * mean, 0.0))
    return float(np.mean(sigma[region]))


def frame_size(img):
    return [int(img.shape[1]), int(img.shape[0])]


def largest_region(stats):
    """Index of the largest region. Largest, not the first one found."""
    return max(range(1, stats.shape[0]), key=lambda i: stats[i][4])


def region_boxes(stats):
    """``{label: (x0, y0, x1, y1)}`` for every region."""
    return {
        i: (
            int(stats[i][0]),
            int(stats[i][1]),
            int(stats[i][0]) + int(stats[i][2]),
            int(stats[i][1]) + int(stats[i][3]),
        )
        for i in range(1, stats.shape[0])
    }


def measure_rect(img, colour_hex, cfg):
    """Measure the largest calibration-colour region as a rectangle, or refuse.

    The measure asks one question: is the region essentially its own bounding
    box? A print area that wraps a curved surface, is crossed by something, is
    clipped by the frame, or is shaded fails that question and is recorded as
    AMBIGUOUS. It is not rounded up to a rectangle.
    """
    mask = colour_mask(img, colour_hex, cfg["colour_tol"])
    labels, stats = components(mask)
    frame = frame_size(img)
    if stats.shape[0] <= 1:
        return {
            "state": NO_REGION,
            "reason": "no calibration-colour region in the render",
            "region_px": 0,
            "regions_found": 0,
            "frame": frame,
        }
    best = largest_region(stats)
    area = int(stats[best][4])
    if area < cfg["min_area_px"]:
        return {
            "state": NO_REGION,
            "reason": f"the largest region is {area}px, below the {cfg['min_area_px']}px floor",
            "region_px": area,
            "regions_found": int(stats.shape[0] - 1),
            "frame": frame,
        }
    x0, y0, w, h = (int(v) for v in stats[best][:4])
    x1, y1 = x0 + w, y0 + h
    region = labels == best
    solidity = area / float(w * h)
    sigma = flat_sigma(img, region, cfg["flat_window_px"])
    touches = (
        x0 <= cfg["edge_margin_px"]
        or y0 <= cfg["edge_margin_px"]
        or x1 >= img.shape[1] - cfg["edge_margin_px"]
        or y1 >= img.shape[0] - cfg["edge_margin_px"]
    )
    reasons = []
    # A print split by something lying across it leaves several comparable
    # regions. The largest one is then a fragment, and its box is not the print.
    others = sorted(
        (int(stats[i][4]) for i in range(1, stats.shape[0]) if i != best), reverse=True
    )
    if others and others[0] >= 0.25 * area:
        reasons.append(
            f"the calibration colour is split: a second region of {others[0]}px sits beside the "
            f"largest {area}px, so something crosses the print and the largest region's box is a fragment"
        )
    if solidity < cfg["solidity_min"]:
        reasons.append(
            f"the region keeps {solidity:.3f} of its own bounding box, below the "
            f"{cfg['solidity_min']:.2f} floor (the print is wrapping a curved surface, so its box is "
            f"not the print area)"
        )
    if touches:
        reasons.append(
            f"the region reaches within {cfg['edge_margin_px']}px of the frame edge (the render is "
            f"clipped, so the box is a lower bound, not the print area)"
        )
    if sigma > cfg["flat_sigma_max"]:
        reasons.append(
            f"inside-region local sigma {sigma:.1f} is above {cfg['flat_sigma_max']:.1f} (the region "
            f"is not a flat printed solid)"
        )
    state = MEASURED if not reasons else AMBIGUOUS
    return {
        "state": state,
        "reason": "; ".join(reasons),
        "frame": frame,
        "rect_px": [x0, y0, x1, y1],
        "region_px": area,
        "solidity": round(solidity, 4),
        "flat_sigma": round(sigma, 1),
        "touches_frame_edge": bool(touches),
        "regions_found": int(stats.shape[0] - 1),
        "colour_tol": cfg["colour_tol"],
    }
