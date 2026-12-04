"""The falsification: a claimed size must explain the render, in both directions."""

from printmockup.measure import fit_face, verify_claim_pixels, verify_claim_recorded
from printmockup.regions import load_render
from printmockup.table import build_shape_row


def _row(renders, cfg, name="rounded_rect", shape="rounded_rect", content_mm=(80, 100)):
    truth = renders[name]
    img = load_render(truth["path"])
    meas = fit_face(img, "#ff0000", cfg, shape, content_mm)
    record = {"name": name, "view": "front", "render_path": truth["path"], "colour": "#ff0000"}
    return img, build_shape_row(record, meas, cfg, "2026-01-01", content_mm)


def _claim(img, cfg, shape, content_mm, claim_mm):
    face = fit_face(img, "#ff0000", cfg, shape, content_mm)
    x0, y0, x1, y1 = face["rect_px"]
    ppm_x = (x1 - x0) / content_mm[0]
    ppm_y = (y1 - y0) / content_mm[1]
    claim_px = [x0, y0, x0 + claim_mm[0] * ppm_x, y0 + claim_mm[1] * ppm_y]
    return verify_claim_pixels(img, "#ff0000", cfg, shape, claim_px, content_mm)


def test_the_measured_size_verifies(renders, cfg):
    img, _ = _row(renders, cfg)
    result = _claim(img, cfg, "rounded_rect", (80, 100), (80, 100))
    assert result["status"] == "PASS", result["reason"]
    assert result["coverage"] == 1.0


def test_a_shrunk_claim_fails_because_printed_pixels_fall_outside_it(renders, cfg):
    img, _ = _row(renders, cfg)
    result = _claim(img, cfg, "rounded_rect", (80, 100), (60, 80))
    assert result["status"] == "FAIL"
    assert "outside the claim" in result["reason"]


def test_a_grown_claim_fails_because_it_overstates_the_face(renders, cfg):
    img, _ = _row(renders, cfg)
    result = _claim(img, cfg, "rounded_rect", (80, 100), (100, 125))
    assert result["status"] == "FAIL"
    assert "overstates" in result["reason"]


def test_a_split_print_can_be_verified_against_its_union(renders, cfg):
    img, _ = _row(renders, cfg, name="split", shape="rect", content_mm=(100, 80))
    good = _claim(img, cfg, "rect", (100, 80), (100, 80))
    assert good["status"] == "PASS", good["reason"]
    short = _claim(img, cfg, "rect", (100, 80), (90, 72))
    assert short["status"] == "FAIL"


def test_a_recorded_row_can_be_falsified_without_reading_pixels(renders, cfg):
    _, row = _row(renders, cfg)
    good = verify_claim_recorded(row, (80, 100), "rounded_rect", (80, 100))
    assert good["status"] == "PASS", good["reason"]
    assert abs(good["px_per_mm"][0] - 5.0) < 0.05
    assert abs(good["px_per_mm"][1] - 5.0) < 0.05

    short = verify_claim_recorded(row, (60, 75), "rounded_rect", (80, 100))
    assert short["status"] == "FAIL"
    assert short["shortfall_mm"]["right"] == 20.0
    assert short["shortfall_mm"]["bottom"] == 25.0


def test_a_row_without_a_measurement_cannot_verify(renders, cfg):
    _, row = _row(renders, cfg)
    empty = dict(row, rect_px=None)
    result = verify_claim_recorded(empty, (80, 100), "rounded_rect", (80, 100))
    assert result["status"] == "FAIL"
    assert result["coverage"] is None
