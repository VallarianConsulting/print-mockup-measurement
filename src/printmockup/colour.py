"""Reading the calibration colour as pixels.

A calibration render is a print file filled with one solid colour. The colour
is the instrument: the pixels within a small distance of it are the print area
the vendor's own mockup drew. Distance is measured in CIE-LAB, which is
perceptual, so a shaded but uncoloured surface sits far away while a slightly
compressed or anti-aliased print edge stays close.

A colour the tool cannot read is refused by name, never mis-read: slicing a hex
string at fixed positions reads ``ff0000`` as ``(240, 0, 0)``, a different
colour and a different mask, with no error.
"""
from __future__ import annotations

import re

import cv2
import numpy as np

#: The refusal state for a malformed colour.
COLOUR_ERROR = "INVALID_COLOUR"


def normalise_colour(value):
    """``'#ff0000'`` or ``'ff0000'`` -> ``'#ff0000'``.

    Anything that is not six hex digits raises, so the caller can refuse the
    measurement instead of measuring against a different colour.
    """
    if not isinstance(value, str):
        raise ValueError(f"{COLOUR_ERROR}: calibration colour {value!r} is not a hex string")
    text = value.strip()
    if text.startswith("#"):
        text = text[1:]
    if not re.fullmatch(r"[0-9a-fA-F]{6}", text):
        raise ValueError(
            f"{COLOUR_ERROR}: calibration colour {value!r} is not six hex digits "
            f"(use '#rrggbb' or 'rrggbb')"
        )
    return "#" + text.lower()


def _lab_reference(colour_hex):
    """The reference colour in OpenCV's 8-bit LAB encoding."""
    r, g, b = (int(colour_hex[i:i + 2], 16) for i in (1, 3, 5))
    return cv2.cvtColor(np.uint8([[[b, g, r]]]), cv2.COLOR_BGR2LAB).reshape(1, 3).astype(np.float32)


def colour_mask(img, colour_hex, colour_tol):
    """The pixels within ``colour_tol`` LAB distance of the calibration colour."""
    colour_hex = normalise_colour(colour_hex)
    lab = cv2.cvtColor(img, cv2.COLOR_BGR2LAB).astype(np.float32)
    distance = np.linalg.norm(lab - _lab_reference(colour_hex), axis=2)
    return (distance <= float(colour_tol)).astype(np.uint8)
