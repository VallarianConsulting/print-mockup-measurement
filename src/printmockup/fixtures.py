"""Synthetic calibration renders.

No artwork, no vendor images: every fixture here is drawn from a known box, so
a test can assert that the measure reports the box that was drawn. Each case is
a solid calibration-colour region on a neutral background, plus the awkward
cases the measure has to handle or refuse: a rounded rectangle with a cut-out,
a disc, a heart, a split print, a second object in the same colour, a shaded
region, an edge-clipped region, a size that disagrees with the vendor content
size, and a render with nothing in it.
"""
from __future__ import annotations

import json
import os

import cv2
import numpy as np

from .colour import normalise_colour
from .shapes import HEART_GEOMETRY

BACKGROUND = "#d9d9d9"
CALIBRATION = "#ff0000"
CANVAS = 1000


def _bgr(colour_hex):
    colour_hex = normalise_colour(colour_hex)
    r, g, b = (int(colour_hex[i:i + 2], 16) for i in (1, 3, 5))
    return (b, g, r)


def _canvas():
    img = np.zeros((CANVAS, CANVAS, 3), np.uint8)
    img[:, :] = _bgr(BACKGROUND)
    return img


def _rect(img, box, colour):
    x0, y0, x1, y1 = box
    img[y0:y1, x0:x1] = colour


def _rounded_rect(img, box, radius, colour):
    """A rounded rectangle whose pixels stay inside ``box`` (x1/y1 exclusive)."""
    x0, y0, x1, y1 = box
    xe, ye = x1 - 1, y1 - 1
    cv2.rectangle(img, (x0 + radius, y0), (xe - radius, ye), colour, -1)
    cv2.rectangle(img, (x0, y0 + radius), (xe, ye - radius), colour, -1)
    for cx, cy in ((x0 + radius, y0 + radius), (xe - radius, y0 + radius),
                   (x0 + radius, ye - radius), (xe - radius, ye - radius)):
        cv2.circle(img, (cx, cy), radius, colour, -1)


def _disc(img, centre, radius, colour):
    cv2.circle(img, centre, radius, colour, -1)


def _heart(img, centre, width, colour):
    """The classic heart curve, scaled to ``width`` and the curve's own aspect.

    Same curve the shape model derives its fill and aspect from, so the drawn
    heart and the reference agree by construction. Returns the box it used.
    """
    height = width / HEART_GEOMETRY["aspect"]
    x0 = int(round(centre[0] - width / 2.0))
    x1 = int(round(centre[0] + width / 2.0))
    y0 = int(round(centre[1] - height / 2.0))
    y1 = int(round(centre[1] + height / 2.0))
    t = np.linspace(0.0, 2.0 * np.pi, 2048, endpoint=False)
    x = 16.0 * np.sin(t) ** 3
    y = 13.0 * np.cos(t) - 5.0 * np.cos(2.0 * t) - 2.0 * np.cos(3.0 * t) - np.cos(4.0 * t)
    sx = (x1 - x0) / (x.max() - x.min())
    sy = (y1 - y0) / (y.max() - y.min())
    px = x0 + (x - x.min()) * sx
    py = y0 + (y.max() - y) * sy
    points = np.stack([px, py], axis=1).astype(np.int32)
    cv2.fillPoly(img, [points], colour)
    return [x0, y0, x1, y1]


def _write(out_dir, name, img):
    path = os.path.join(out_dir, f"{name}.png")
    if not cv2.imwrite(path, img):
        raise RuntimeError(f"could not write {path}")
    return path


def generate(out_dir):
    """Draw every fixture into ``out_dir`` and return the ground truth.

    The returned mapping is written to ``fixtures.json`` as well, so a reader
    can see the box each render was drawn with.
    """
    os.makedirs(out_dir, exist_ok=True)
    red = _bgr(CALIBRATION)
    bg = _bgr(BACKGROUND)
    truth = {}

    def record(name, path, **fields):
        truth[name] = dict(path=path, **fields)

    # A solid rectangle at a known box. The vendor content size has the same
    # aspect as the drawn box, so the size check can pass.
    img = _canvas()
    _rect(img, (200, 250, 700, 650), red)
    record("rect", _write(out_dir, "rect", img), kind="rect", box=[200, 250, 700, 650],
           content_mm=[100, 80], expect="MEASURED")

    # A rounded rectangle carrying a cut-out, i.e. the printable face of a
    # phone case. The measure has to report the face and measure the rounding
    # and the cut-out rather than assume them.
    img = _canvas()
    _rounded_rect(img, (300, 250, 700, 750), 40, red)
    cv2.circle(img, (500, 290), 30, bg, -1)
    record("rounded_rect", _write(out_dir, "rounded_rect", img), kind="rounded_rect",
           box=[300, 250, 700, 750], radius=40, cutout=[470, 260, 530, 320],
           content_mm=[80, 100], expect="MEASURED")

    # A disc.
    img = _canvas()
    _disc(img, (500, 500), 180, red)
    record("disc", _write(out_dir, "disc", img), kind="circle", box=[320, 320, 681, 681],
           radius=180, content_mm=[60, 60], expect="MEASURED")

    # A heart, drawn from the same curve the shape model derives its numbers
    # from.
    img = _canvas()
    heart_box = _heart(img, (500, 500), 300, red)
    record("heart", _write(out_dir, "heart", img), kind="heart", box=heart_box,
           content_mm=[60, 60], expect="MEASURED")

    # A print crossed by something (a drawstring): two fragments of one face.
    # The box rule refuses this; the shape-aware rule unions the fragments.
    img = _canvas()
    _rect(img, (200, 250, 700, 650), red)
    img[250:650, 440:460] = bg
    record("split", _write(out_dir, "split", img), kind="rect", box=[200, 250, 700, 650],
           content_mm=[100, 80], expect="MEASURED",
           box_rule="AMBIGUOUS")

    # A second object in the same calibration colour, outside the face. It must
    # be excluded by the shape fit, not by the colour mask.
    img = _canvas()
    _rounded_rect(img, (300, 250, 600, 750), 30, red)
    _rect(img, (650, 100, 750, 200), red)
    record("decoy", _write(out_dir, "decoy", img), kind="rounded_rect",
           box=[300, 250, 600, 750], content_mm=[60, 100], expect="MEASURED",
           decoy_box=[650, 100, 750, 200])

    # A textured region: the colour is right, the surface is not flat. A fine
    # banding pattern (a halftone, a photographed fabric) is drawn inside the
    # print area. A mid-grey calibration colour is used so the banding has
    # headroom and does not clip, and the banding's amplitude stays inside the
    # colour tolerance so the mask stays one region: the flatness gate, not the
    # colour mask, is what refuses this render.
    img = _canvas()
    grey = _bgr("#808080")
    _rect(img, (200, 250, 700, 650), grey)
    banding = 20.0 * np.sin(2.0 * np.pi * np.arange(500) / 8.0)
    patch = np.clip(128 + banding[None, :, None], 0, 255).astype(np.uint8)
    img[250:650, 200:700] = np.broadcast_to(patch, (400, 500, 3))
    record("textured", _write(out_dir, "textured", img), kind="rect", box=[200, 250, 700, 650],
           content_mm=[100, 80], expect="AMBIGUOUS", colour="#808080")

    # A region clipped by the frame: its box is a lower bound, not the print.
    img = _canvas()
    _rect(img, (0, 200, 400, 700), red)
    record("clipped", _write(out_dir, "clipped", img), kind="rect", box=[0, 200, 400, 700],
           content_mm=[80, 100], expect="AMBIGUOUS")

    # A rectangle whose aspect disagrees with the vendor's own content size.
    img = _canvas()
    _rect(img, (200, 250, 700, 650), red)
    record("wrong_size", _write(out_dir, "wrong_size", img), kind="rect",
           box=[200, 250, 700, 650], content_mm=[100, 100], expect="AMBIGUOUS")

    # Nothing of the calibration colour.
    record("empty", _write(out_dir, "empty", _canvas()), kind=None, box=None, expect="NO_REGION")

    # Below the area floor.
    img = _canvas()
    _rect(img, (480, 480, 520, 520), red)
    record("tiny", _write(out_dir, "tiny", img), kind="rect", box=[480, 480, 520, 520],
           content_mm=[10, 10], expect="NO_REGION")

    with open(os.path.join(out_dir, "fixtures.json"), "w") as handle:
        json.dump({"background": BACKGROUND, "calibration": CALIBRATION, "renders": truth},
                  handle, indent=2, sort_keys=True)
        handle.write("\n")
    return truth


def main(out_dir):
    truth = generate(out_dir)
    for name in sorted(truth):
        print(f"  {name}: {truth[name]['path']}")
    return truth


if __name__ == "__main__":  # pragma: no cover
    import sys

    main(sys.argv[1] if len(sys.argv) > 1 else "renders")
