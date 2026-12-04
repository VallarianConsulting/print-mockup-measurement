"""The table: attributed rows, one per key, and a failed re-measure never
destroys a rectangle that was measured."""

import json

from printmockup.table import build_row, key_of, read_table, write_row


def _measured(record, cfg, measured_on="2026-01-01"):
    meas = {
        "state": "MEASURED",
        "reason": "",
        "frame": [1000, 1000],
        "rect_px": [100, 100, 600, 500],
        "region_px": 200000,
        "solidity": 0.999,
        "flat_sigma": 0.0,
        "touches_frame_edge": False,
        "regions_found": 1,
    }
    return build_row(record, meas, cfg, measured_on)


def _failed(record, cfg, measured_on="2026-02-01"):
    meas = {
        "state": "AMBIGUOUS",
        "reason": "the region reaches within 6px of the frame edge",
        "frame": [1000, 1000],
        "rect_px": [0, 100, 600, 500],
        "region_px": 200000,
        "solidity": 0.999,
        "flat_sigma": 0.0,
        "touches_frame_edge": True,
        "regions_found": 1,
    }
    return build_row(record, meas, cfg, measured_on)


RECORD = {"name": "case", "view": "front", "render_path": "case.png", "colour": "#ff0000"}


def test_a_row_is_attributed_to_its_render_and_thresholds(tmp_path, cfg):
    path = str(tmp_path / "table.json")
    row = _measured(RECORD, cfg)
    write_row(path, row)
    table = read_table(path)
    assert table["rows"][0]["source"] == "case.png"
    assert table["rows"][0]["thresholds"]["colour_tol"] == cfg["colour_tol"]
    assert table["rows"][0]["tool"].startswith("printmockup/")
    assert key_of(table["rows"][0]) == "case::front"


def test_the_same_key_is_replaced_and_other_keys_are_kept(tmp_path, cfg):
    path = str(tmp_path / "table.json")
    write_row(path, _measured(RECORD, cfg))
    other = dict(RECORD, view="back")
    write_row(path, _measured(other, cfg))
    write_row(path, _measured(dict(RECORD, render_path="case-v2.png"), cfg, "2026-01-02"))
    rows = read_table(path)["rows"]
    assert [key_of(r) for r in rows] == ["case::back", "case::front"]
    assert rows[1]["source"] == "case-v2.png"


def test_a_failed_re_measure_keeps_the_earlier_rectangle(tmp_path, cfg):
    path = str(tmp_path / "table.json")
    write_row(path, _measured(RECORD, cfg))
    write_row(path, _failed(RECORD, cfg))
    row = read_table(path)["rows"][0]
    assert row["usable"] is True
    assert row["rect_px"] == [100, 100, 600, 500]
    assert row["last_attempt"]["state"] == "AMBIGUOUS"
    assert row["last_attempt"]["measured"]["touches_frame_edge"] is True
    assert "earlier measured row is kept" in row["note"]


def test_in_place_keeps_the_row_position(tmp_path, cfg):
    path = str(tmp_path / "table.json")
    write_row(path, _measured(RECORD, cfg))
    write_row(path, _measured(dict(RECORD, view="back"), cfg))
    write_row(path, _measured(dict(RECORD, view="front"), cfg, "2026-03-01"), in_place=True)
    rows = read_table(path)["rows"]
    assert [key_of(r) for r in rows] == ["case::front", "case::back"]


def test_a_missing_table_is_an_empty_table_with_its_note(tmp_path):
    table = read_table(str(tmp_path / "nothing.json"))
    assert table["rows"] == []
    assert "refusal" in table["note"]


def test_a_file_that_is_not_a_table_raises(tmp_path):
    path = tmp_path / "bad.json"
    path.write_text(json.dumps({"nope": []}))
    try:
        read_table(str(path))
    except ValueError as exc:
        assert "no rows list" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("expected ValueError")
