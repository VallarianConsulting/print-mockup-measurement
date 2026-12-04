"""The CLI contract: exit codes, dry runs, env-driven thresholds, and the
fixtures subcommand."""

import json
import os
import subprocess
import sys


def _run(args, env=None, cwd=None):
    full_env = dict(os.environ)
    full_env.update(env or {})
    return subprocess.run(
        [sys.executable, "-m", "printmockup", *args],
        capture_output=True,
        text=True,
        env=full_env,
        cwd=cwd,
    )


def test_fixtures_subcommand_writes_the_suite(tmp_path):
    result = _run(["fixtures", "--out", str(tmp_path / "renders")])
    assert result.returncode == 0, result.stderr
    truth = json.loads((tmp_path / "renders" / "fixtures.json").read_text())
    assert "rect" in truth["renders"]
    assert os.path.exists(truth["renders"]["rect"]["path"])


def test_measure_writes_a_row_and_exits_zero(renders, tmp_path):
    table = tmp_path / "table.json"
    result = _run(
        ["measure", "--render", renders["rect"]["path"], "--name", "tee", "--view", "front",
         "--table", str(table), "--json"]
    )
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["row"]["state"] == "MEASURED"
    assert payload["row"]["rect_px"] == renders["rect"]["box"]
    assert json.loads(table.read_text())["rows"][0]["name"] == "tee"


def test_dry_run_does_not_write(tmp_path, renders):
    table = tmp_path / "table.json"
    result = _run(
        ["measure", "--render", renders["rect"]["path"], "--name", "tee", "--view", "front",
         "--table", str(table), "--dry-run"]
    )
    assert result.returncode == 0, result.stderr
    assert not table.exists()


def test_ambiguous_measure_exits_three(renders, tmp_path):
    result = _run(
        ["measure", "--render", renders["textured"]["path"], "--name", "tee", "--view", "front",
         "--colour", renders["textured"]["colour"],
         "--table", str(tmp_path / "table.json"), "--dry-run"]
    )
    assert result.returncode == 3, result.stdout + result.stderr
    assert "AMBIGUOUS" in result.stdout


def test_no_region_exits_four(renders, tmp_path):
    result = _run(
        ["measure", "--render", renders["empty"]["path"], "--name", "tee", "--view", "front",
         "--table", str(tmp_path / "table.json"), "--dry-run"]
    )
    assert result.returncode == 4


def test_a_bad_colour_exits_two(renders, tmp_path):
    result = _run(
        ["measure", "--render", renders["rect"]["path"], "--name", "tee", "--view", "front",
         "--colour", "red", "--dry-run"]
    )
    assert result.returncode == 2
    assert "INVALID_COLOUR" in result.stderr


def test_the_thresholds_come_from_the_environment(renders, tmp_path):
    result = _run(
        ["measure", "--render", renders["rect"]["path"], "--name", "tee", "--view", "front",
         "--dry-run"],
        env={"PM_SOLIDITY_MIN": "1.01"},
    )
    assert result.returncode == 3, result.stdout + result.stderr
    assert "1.01" in result.stdout


def test_verify_passes_on_the_measured_size_and_fails_on_a_wrong_one(renders):
    good = _run(
        ["verify", "--render", renders["rounded_rect"]["path"], "--shape", "rounded_rect",
         "--content-mm", "80x100", "--claim-mm", "80x100"]
    )
    assert good.returncode == 0, good.stdout + good.stderr
    assert '"status": "PASS"' in good.stdout

    bad = _run(
        ["verify", "--render", renders["rounded_rect"]["path"], "--shape", "rounded_rect",
         "--content-mm", "80x100", "--claim-mm", "60x75"]
    )
    assert bad.returncode == 1
    assert '"status": "FAIL"' in bad.stdout


def test_verify_against_a_recorded_row(renders, tmp_path):
    table = tmp_path / "table.json"
    measured = _run(
        ["measure", "--render", renders["rounded_rect"]["path"], "--name", "case", "--view", "front",
         "--shape", "rounded_rect", "--content-mm", "80x100", "--table", str(table)]
    )
    assert measured.returncode == 0, measured.stdout + measured.stderr

    good = _run(
        ["verify", "--row", "case::front", "--table", str(table), "--content-mm", "80x100",
         "--claim-mm", "80x100"]
    )
    assert good.returncode == 0, good.stdout + good.stderr

    bad = _run(
        ["verify", "--row", "case::front", "--table", str(table), "--content-mm", "80x100",
         "--claim-mm", "60x75"]
    )
    assert bad.returncode == 1
