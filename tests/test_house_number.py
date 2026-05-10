"""Tests for house number normalization and matching."""

from infobel_pipeline.match import house_numbers_match, normalize_house_number


def test_normalize_house_number_strips_spaces():
    assert normalize_house_number("12 A") == "12a"
    assert normalize_house_number("12  B") == "12b"
    assert normalize_house_number("12bus3") == "12bus3"


def test_normalize_house_number_lowercases():
    assert normalize_house_number("12A") == "12a"
    assert normalize_house_number("25/1") == "25/1"


def test_normalize_house_number_handles_empty():
    assert normalize_house_number("") == ""
    assert normalize_house_number(None) == ""


def test_house_numbers_match_exact():
    assert house_numbers_match("12", "12") is True
    assert house_numbers_match("12A", "12A") is True


def test_house_numbers_match_space_variants():
    assert house_numbers_match("12 A", "12a") is True
    assert house_numbers_match("12a", "12 a") is True
    assert house_numbers_match("12  bus 3", "12bus3") is True


def test_house_numbers_match_mismatch():
    assert house_numbers_match("12", "13") is False
    assert house_numbers_match("12A", "12B") is False


def test_house_numbers_match_empty():
    assert house_numbers_match("", "12") is False
    assert house_numbers_match("12", "") is False
    assert house_numbers_match(None, None) is False


# ---------------------------------------------------------------------------
# Additional coverage: ranges, slashes, "bte" variant, integer input
# ---------------------------------------------------------------------------


def test_normalize_house_number_ranges():
    """House-number ranges like '12-14' should pass through unchanged."""
    assert normalize_house_number("12-14") == "12-14"


def test_normalize_house_number_slashes():
    """Multi-slash house numbers like '12/1/2' should stay intact."""
    assert normalize_house_number("12/1/2") == "12/1/2"


def test_normalize_house_number_bte_variant():
    """'bte' (bte/bis variant) is preserved; spaces are stripped."""
    assert normalize_house_number("12 bte 5") == "12bte5"


def test_house_numbers_match_ranges():
    """Identical range notation should match."""
    assert house_numbers_match("12-14", "12-14") is True


def test_house_numbers_match_slash_variants():
    """Slash-based house numbers should match when identical."""
    assert house_numbers_match("25/1", "25/1") is True


def test_normalize_house_number_integer_input():
    """normalize_house_number may receive ints from data; should return str."""
    assert normalize_house_number(12) == "12"
