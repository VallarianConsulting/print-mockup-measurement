"""The shape-aware measure: fit the face the product actually prints on."""

import pytest

from printmockup.measure import fit_face
from printmockup.regions import load_render
from printmockup.shapes import HEART_GEOMETRY, SHAPE_MODELS, parse_mm


def _fit(renders, name, cfg, shape, content_mm):
    img = load_render(renders[name]["path"])
    assert img is not None
    return fit_face(img, "#ff0000", cfg, shape, content_mm)


def _close(actual, expected, tolerance=3):
    return all(abs(a - e) <= tolerance for a, e in zip(actual, expected))


def test_rounded_rect_with_a_cutout_is_measured(renders, cfg):
    truth = renders["rounded_rect"]
    result = _fit(renders, "rounded_rect", cfg, "rounded_rect", tuple(truth["content_mm"]))
    assert result["state"] == "MEASURED", result["reason"]
    assert result["shape"] == "rounded_rect"
    assert _close(result["rect_px"], truth["box"], 2)
    # The non-print area is measured, not assumed: the corner rounding comes
    # back at the drawn radius and the cut-out at its own box.
    assert 30 <= result["fit"]["corner_radius_px"] <= 50
    assert _close(result["fit"]["cutout_bbox_px"], truth["cutout"], 4)
    assert result["fit"]["fill_basis"].startswith("the face's own")


def test_disc_is_measured_as_a_disc(renders, cfg):
    truth = renders["disc"]
    result = _fit(renders, "disc", cfg, "circle", tuple(truth["content_mm"]))
    assert result["state"] == "MEASURED", result["reason"]
    assert _close(result["rect_px"], truth["box"], 3)
    assert abs(result["fit"]["radius_px"] - truth["radius"]) <= 2
    assert _close(result["fit"]["centre_px"], [500, 500], 2)


def test_heart_is_measured_against_the_derived_curve(renders, cfg):
    truth = renders["heart"]
    result = _fit(renders, "heart", cfg, "heart", tuple(truth["content_mm"]))
    assert result["state"] == "MEASURED", result["reason"]
    assert _close(result["rect_px"], truth["box"], 4)
    assert result["fit"]["aspect_reference"] == HEART_GEOMETRY["aspect"]
    assert 0.58 <= result["fit"]["fill"] <= 0.76


def test_split_print_is_one_face_for_the_shape_rule(renders, cfg):
    truth = renders["split"]
    result = _fit(renders, "split", cfg, "rect", tuple(truth["content_mm"]))
    assert result["state"] == "MEASURED", result["reason"]
    assert _close(result["rect_px"], truth["box"], 2)


def test_same_colour_object_outside_the_face_is_excluded(renders, cfg):
    truth = renders["decoy"]
    result = _fit(renders, "decoy", cfg, "rounded_rect", tuple(truth["content_mm"]))
    assert result["state"] == "MEASURED", result["reason"]
    # The decoy lies outside the face's own box; the shape fit keeps it out.
    assert _close(result["rect_px"], truth["box"], 2)
    assert result["rect_px"][2] < truth["decoy_box"][0]


def test_a_size_that_disagrees_with_the_vendor_content_size_is_refused(renders, cfg):
    truth = renders["wrong_size"]
    result = _fit(renders, "wrong_size", cfg, "rect", tuple(truth["content_mm"]))
    assert result["state"] == "AMBIGUOUS"
    assert "aspect" in result["reason"]
    assert result["fit"]["aspect_error"] > SHAPE_MODELS["rect"]["aspect_tol"]


def test_no_content_size_means_the_mm_check_cannot_pass(renders, cfg):
    result = _fit(renders, "rect", cfg, "rect", None)
    assert result["state"] == "AMBIGUOUS"
    assert "no vendor content size" in result["reason"]


def test_a_disc_offered_as_a_heart_is_refused(renders, cfg):
    result = _fit(renders, "disc", cfg, "heart", (60, 60))
    assert result["state"] == "AMBIGUOUS"
    assert "aspect" in result["reason"] or "band" in result["reason"]


def test_unknown_shape_raises(renders, cfg):
    img = load_render(renders["rect"]["path"])
    with pytest.raises(ValueError):
        fit_face(img, "#ff0000", cfg, "hexagon", (10, 10))


@pytest.mark.parametrize("bad", ["80", "80x", "x80", "80x165x2", ""])
def test_unparseable_mm_is_refused(bad):
    with pytest.raises(ValueError):
        parse_mm(bad)


def test_mm_parse_accepts_the_multiplication_sign():
    assert parse_mm(" 80 × 165 ") == (80.0, 165.0)
