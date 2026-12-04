"""Measure where a print area actually lands in a vendor's mockup render.

The package is deliberately small: a colour mask, a region measure with gates
that refuse rather than round up, and a shape-aware measure for print areas
that are not rectangles. See the README for the reasoning.
"""

from .measure import fit_face, verify_claim_pixels, verify_claim_recorded
from .regions import measure_rect

__all__ = ["fit_face", "measure_rect", "verify_claim_pixels", "verify_claim_recorded"]
