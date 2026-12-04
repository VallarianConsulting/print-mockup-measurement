"""Shared fixtures: the synthetic renders, generated once per session."""

import pytest

from printmockup import config, fixtures


@pytest.fixture(scope="session")
def renders(tmp_path_factory):
    """Every synthetic render, with the box it was drawn with."""
    out = tmp_path_factory.mktemp("renders")
    return fixtures.generate(str(out))


@pytest.fixture()
def cfg():
    """Default thresholds, with no environment influence."""
    return config.load({"table_path": "unused.json"})
