"""Tests for confidence tier assignment and match selection.

Tier thresholds in assign_tier (from match.py):

    exact:  name >= 98, street >= 95, postcode=True, housenum=True
    high:   name >= 90, street >= 85, postcode=True
    medium: name >= 75, street >= 75, postcode=True
    low:    name >= 65, street >= 70, postcode=True
    no_match: everything else

All tiers above "no_match" require postcode_match=True.
The "exact" tier additionally requires housenum_match=True.
"""

from infobel_pipeline.config import MatchConfig
from infobel_pipeline.match import assign_tier, find_best_address_match, find_best_place_match

# ---------------------------------------------------------------------------
# Boundary tests: at threshold and one point below each threshold
# ---------------------------------------------------------------------------


def test_exact_tier_at_threshold():
    assert assign_tier(98, 95, True, True) == "exact"


def test_exact_tier_above_threshold():
    assert assign_tier(99, 96, True, True) == "exact"
    assert assign_tier(100, 100, True, True) == "exact"


def test_exact_tier_name_one_below_falls_to_high():
    assert assign_tier(97, 95, True, True) == "high"


def test_exact_tier_street_one_below_falls_to_high():
    assert assign_tier(98, 94, True, True) == "high"


def test_exact_tier_requires_house_number():
    # housenum_match=False prevents exact, falls through to high
    assert assign_tier(98, 95, True, False) == "high"
    assert assign_tier(100, 100, True, False) == "high"


def test_exact_tier_requires_postcode():
    # postcode_match=False prevents all tiers
    assert assign_tier(98, 95, False, True) == "no_match"


def test_high_tier_at_threshold():
    assert assign_tier(90, 85, True, True) == "high"
    assert assign_tier(90, 85, True, False) == "high"


def test_high_tier_above_threshold():
    assert assign_tier(95, 90, True, False) == "high"


def test_high_tier_name_one_below_falls_to_medium():
    assert assign_tier(89, 85, True, False) == "medium"


def test_high_tier_street_one_below_falls_to_medium():
    assert assign_tier(90, 84, True, False) == "medium"


def test_high_tier_requires_postcode():
    assert assign_tier(90, 85, False, False) == "no_match"
    assert assign_tier(90, 85, False, True) == "no_match"


def test_medium_tier_at_threshold():
    assert assign_tier(75, 75, True, False) == "medium"


def test_medium_tier_above_threshold():
    assert assign_tier(80, 78, True, False) == "medium"


def test_medium_tier_name_one_below_falls_to_low():
    assert assign_tier(74, 75, True, False) == "low"


def test_medium_tier_street_one_below_falls_to_low():
    assert assign_tier(75, 74, True, False) == "low"


def test_medium_tier_requires_postcode():
    assert assign_tier(75, 75, False, False) == "no_match"


def test_low_tier_at_threshold():
    assert assign_tier(65, 70, True, False) == "low"


def test_low_tier_above_threshold():
    assert assign_tier(70, 72, True, False) == "low"


def test_low_tier_name_one_below_is_no_match():
    assert assign_tier(64, 70, True, False) == "no_match"


def test_low_tier_street_one_below_is_no_match():
    assert assign_tier(65, 69, True, False) == "no_match"


def test_low_tier_requires_postcode():
    assert assign_tier(65, 70, False, False) == "no_match"


def test_no_match_tier():
    assert assign_tier(30, 40, True, False) == "no_match"
    assert assign_tier(20, 20, False, False) == "no_match"
    assert assign_tier(0, 0, True, True) == "no_match"


# ---------------------------------------------------------------------------
# Integration tests: find_best_place_match and find_best_address_match
# ---------------------------------------------------------------------------


def firm(overrides=None):
    data = {
        "company_id": "firm-1",
        "normalized_name": "garage central",
        "normalized_trade": "",
        "parsed_street": "rue de nimy",
        "parsed_house_number": "12",
        "parsed_postcode": "7000",
    }
    data.update(overrides or {})
    return data


def place(overrides=None):
    data = {
        "id": "place-1",
        "normalized_name": "garage central",
        "normalized_street": "rue de nimy 12",
        "address_freeform": "Rue de Nimy 12",
        "parsed_street": "rue de nimy",
        "parsed_house_number": "12",
        "postcode": "7000",
        "locality": "Mons",
        "lon": 4.0,
        "lat": 50.0,
    }
    data.update(overrides or {})
    return data


def address(overrides=None):
    data = {
        "id": "addr-1",
        "street": "Rue de Nimy",
        "house_number": "12",
        "postcode": "7000",
        "lon": 4.0,
        "lat": 50.0,
    }
    data.update(overrides or {})
    return data


def test_place_match_requires_address_signal_not_just_postcode_and_name():
    match = find_best_place_match(
        firm(),
        [
            place(
                {
                    "id": "wrong-street",
                    "address_freeform": "Rue des Fripiers 12, 7000 Mons, Belgium",
                    "normalized_street": "rue des fripiers 12",
                    "parsed_street": "rue des fripiers",
                    "parsed_house_number": "12",
                }
            )
        ],
    )

    assert match is None


def test_place_match_uses_house_number_for_exact_confidence():
    match = find_best_place_match(firm(), [place()])

    assert match["place"]["id"] == "place-1"
    assert match["confidence_tier"] == "exact"
    assert match["house_number_match"] is True
    assert match["candidate_count"] == 1


def test_place_match_uses_preparsed_place_address_fields():
    match = find_best_place_match(
        firm(),
        [
            place(
                {
                    "address_freeform": "Unparseable display text",
                    "normalized_street": "unparseable display text",
                    "parsed_street": "rue de nimy",
                    "parsed_house_number": "12",
                }
            )
        ],
    )

    assert match["confidence_tier"] == "exact"


def test_address_fallback_rejects_weak_street_match_without_house_number():
    match = find_best_address_match(
        firm(),
        [
            address(
                {
                    "id": "weak",
                    "street": "Rue des Fripiers",
                    "house_number": "99",
                }
            )
        ],
    )

    assert match is None


def test_address_fallback_rejects_same_street_with_wrong_house_number():
    match = find_best_address_match(
        firm(),
        [
            address(
                {
                    "id": "wrong-house",
                    "house_number": "99",
                }
            )
        ],
    )

    assert match is None


def test_address_fallback_accepts_street_and_house_number_match():
    match = find_best_address_match(firm(), [address()])

    assert match["address"]["id"] == "addr-1"
    assert match["house_number_match"] is True
    assert match["candidate_count"] == 1


def test_address_fallback_thresholds_are_configurable():
    strict = MatchConfig(address_min_street_with_housenum=100)
    match = find_best_address_match(
        firm({"parsed_street": "rue nimy"}),
        [address({"street": "Rue de Nimy"})],
        config=strict,
    )

    assert match is None
