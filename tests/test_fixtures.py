"""The fixtures themselves: synthetic, known, and reproducible."""

import json
import os

import cv2
import numpy as np

from printmockup import fixtures
from printmockup.colour import colour_mask
from printmockup.regions import bbox


def test_the_suite_is_reproducible(tmp_path):
    first = fixtures.generate(str(tmp_path / "a"))
    second = fixtures.generate(str(tmp_path / "b"))
    assert sorted(first) == sorted(second)
    for name in sorted(first):
        a = cv2.imread(first[name]["path"], cv2.IMREAD_COLOR)
        b = cv2.imread(second[name]["path"], cv2.IMREAD_COLOR)
        assert np.array_equal(a, b), name


def test_every_render_is_drawn_at_a_known_box(tmp_path):
    truth = fixtures.generate(str(tmp_path / "renders"))
    for name, record in truth.items():
        assert os.path.exists(record["path"])
        img = cv2.imread(record["path"], cv2.IMREAD_COLOR)
        mask = colour_mask(img, record.get("colour", fixtures.CALIBRATION), 22.0)
        found = bbox(mask.astype(bool))
        if record["box"] is None:
            assert found is None, name
        elif record["expect"] != "NO_REGION":
            # The decoy case has a second object, so its mask box is larger than
            # the face. Every other drawn case is within a pixel of its box: a
            # rasteriser can put the extreme row/column one pixel out.
            if name != "decoy":
                assert all(abs(a - b) <= 1 for a, b in zip(found, record["box"])), (name, found)


def test_the_background_is_neutral_and_the_calibration_colour_is_not(tmp_path):
    truth = fixtures.generate(str(tmp_path / "renders"))
    empty = cv2.imread(truth["empty"]["path"], cv2.IMREAD_COLOR)
    assert tuple(int(v) for v in empty[0, 0]) == (217, 217, 217)  # #d9d9d9 in BGR
    rect = cv2.imread(truth["rect"]["path"], cv2.IMREAD_COLOR)
    assert tuple(int(v) for v in rect[300, 300]) == (0, 0, 255)  # #ff0000 in BGR


def test_the_suite_records_the_ground_truth(tmp_path):
    truth = fixtures.generate(str(tmp_path / "renders"))
    payload = json.loads((tmp_path / "renders" / "fixtures.json").read_text())
    assert payload["calibration"] == "#ff0000"
    assert payload["renders"]["rounded_rect"]["content_mm"] == [80, 100]
    assert truth["split"]["box_rule"] == "AMBIGUOUS"
