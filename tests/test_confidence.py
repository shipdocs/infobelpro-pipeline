"""Tests for confidence tier assignment and match selection."""

from infobel_pipeline.match import assign_tier, find_best_address_match, find_best_place_match


def test_exact_tier():
    assert assign_tier(99, 96, True, True) == "exact"
    assert assign_tier(98, 95, True, True) == "exact"


def test_high_tier():
    assert assign_tier(90, 85, True, True) == "high"
    assert assign_tier(90, 85, True, False) == "high"


def test_medium_tier():
    assert assign_tier(80, 78, True, False) == "medium"
    assert assign_tier(75, 75, True, False) == "medium"


def test_low_tier():
    assert assign_tier(70, 72, True, False) == "low"
    assert assign_tier(65, 70, True, False) == "low"


def test_no_match_tier():
    assert assign_tier(30, 40, True, False) == "no_match"
    assert assign_tier(20, 20, False, False) == "no_match"


def test_tier_requires_postcode_for_high():
    assert assign_tier(90, 85, False, False) == "no_match"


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
            place({
                "id": "wrong-street",
                "address_freeform": "Rue des Fripiers 12, 7000 Mons, Belgium",
                "normalized_street": "rue des fripiers 12",
            })
        ],
    )

    assert match is None


def test_place_match_uses_house_number_for_exact_confidence():
    match = find_best_place_match(firm(), [place()])

    assert match["place"]["id"] == "place-1"
    assert match["confidence_tier"] == "exact"
    assert match["house_number_match"] is True
    assert match["candidate_count"] == 1


def test_address_fallback_rejects_weak_street_match_without_house_number():
    match = find_best_address_match(
        firm(),
        [
            address({
                "id": "weak",
                "street": "Rue des Fripiers",
                "house_number": "99",
            })
        ],
    )

    assert match is None


def test_address_fallback_rejects_same_street_with_wrong_house_number():
    match = find_best_address_match(
        firm(),
        [
            address({
                "id": "wrong-house",
                "house_number": "99",
            })
        ],
    )

    assert match is None


def test_address_fallback_accepts_street_and_house_number_match():
    match = find_best_address_match(firm(), [address()])

    assert match["address"]["id"] == "addr-1"
    assert match["house_number_match"] is True
    assert match["candidate_count"] == 1
