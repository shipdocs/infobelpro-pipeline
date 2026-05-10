"""Tests for command-line defaults."""

from infobel_pipeline.__main__ import _parse_args


def test_main_default_input_path_matches_assignment_file():
    args = _parse_args([])

    assert args.input_path == "data/infobelpro_firms_mons.parquet"
