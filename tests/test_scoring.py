"""Tests for the compute_total_score scoring formula."""

from infobel_pipeline.match import compute_total_score


def test_total_score_basic():
    """Verify weighted sum: 50% name + 35% street + postcode + housenum bonuses."""
    # name=80 -> 80*0.50 = 40, street=60 -> 60*0.35 = 21, pc=True +12, hn=True +10 = 83.0
    assert compute_total_score(80, 60, True, True) == 83.0


def test_total_score_no_housenum():
    """House-number bonus is 0 when housenum_match is False."""
    # name=80 -> 40, street=60 -> 21, pc=True +12, hn=False +0 = 73.0
    assert compute_total_score(80, 60, True, False) == 73.0


def test_total_score_no_postcode():
    """Postcode bonus is 0 when postcode_match is False."""
    # name=80 -> 40, street=60 -> 21, pc=False +0, hn=True +10 = 71.0
    assert compute_total_score(80, 60, False, True) == 71.0


def test_total_score_with_boost():
    """NACE boost is added on top of the weighted sum."""
    # name=80 -> 40, street=60 -> 21, pc=True +12, hn=False +0, boost=2.5 = 75.5
    assert compute_total_score(80, 60, True, False, boost=2.5) == 75.5


def test_total_score_rounding():
    """Result is rounded to 2 decimal places."""
    # name=33 -> 16.5, street=47 -> 16.45, pc=True +12, hn=True +10 = 54.95
    result = compute_total_score(33, 47, True, True)
    assert result == 54.95
    assert result == round(result, 2)


def test_total_score_zero_inputs():
    """All-zero inputs should produce 0.0."""
    assert compute_total_score(0, 0, False, False) == 0.0


def test_total_score_perfect_inputs():
    """Perfect scores: name=100, street=100, pc=True, hn=True = 50+35+12+10 = 107.0."""
    assert compute_total_score(100, 100, True, True) == 107.0
