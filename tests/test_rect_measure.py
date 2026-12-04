"""The box rule: a rectangle is measured, and everything else is refused."""

import pytest

from printmockup.colour import COLOUR_ERROR, normalise_colour
from printmockup.regions import load_render, measure_rect


def _measure(renders, name, cfg):
    img = load_render(renders[name]["path"])
    assert img is not None
    return measure_rect(img, renders[name].get("colour", "#ff0000"), cfg)


def test_solid_rect_is_measured_at_the_drawn_box(renders, cfg):
    result = _measure(renders, "rect", cfg)
    assert result["state"] == "MEASURED"
    assert result["reason"] == ""
    assert result["rect_px"] == renders["rect"]["box"]
    assert result["solidity"] >= 0.99
    assert result["touches_frame_edge"] is False


def test_split_print_is_refused_by_the_box_rule(renders, cfg):
    result = _measure(renders, "split", cfg)
    assert result["state"] == "AMBIGUOUS"
    assert "split" in result["reason"]
    assert result["rect_px"] != renders["split"]["box"]


def test_region_clipped_by_the_frame_is_refused(renders, cfg):
    result = _measure(renders, "clipped", cfg)
    assert result["state"] == "AMBIGUOUS"
    assert "frame edge" in result["reason"]
    assert result["touches_frame_edge"] is True


def test_shaded_region_is_refused(renders, cfg):
    result = _measure(renders, "textured", cfg)
    assert result["state"] == "AMBIGUOUS"
    assert "local sigma" in result["reason"]
    assert result["flat_sigma"] > cfg["flat_sigma_max"]


def test_empty_render_is_no_region(renders, cfg):
    result = _measure(renders, "empty", cfg)
    assert result["state"] == "NO_REGION"
    assert result["region_px"] == 0


def test_region_below_the_area_floor_is_no_region(renders, cfg):
    result = _measure(renders, "tiny", cfg)
    assert result["state"] == "NO_REGION"
    assert "floor" in result["reason"]


def test_a_bare_hex_colour_is_read_as_the_same_colour(renders, cfg):
    img = load_render(renders["rect"]["path"])
    with_hash = measure_rect(img, "#ff0000", cfg)
    bare = measure_rect(img, "ff0000", cfg)
    assert bare["rect_px"] == with_hash["rect_px"]
    assert bare["state"] == with_hash["state"]


@pytest.mark.parametrize("bad", ["red", "#ff00", "ff00000", "", "#GGGGGG", None])
def test_unreadable_colour_is_refused_by_name(bad):
    with pytest.raises(ValueError) as excinfo:
        normalise_colour(bad)
    assert COLOUR_ERROR in str(excinfo.value)


def test_uppercase_colour_is_normalised():
    assert normalise_colour("FF0000") == "#ff0000"
