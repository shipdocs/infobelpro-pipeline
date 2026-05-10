"""Tests for Belgian address parsing."""

from infobel_pipeline.normalize import parse_address


def test_standard_belgian_address():
    result = parse_address("Rue de Nimy 45, 7000 Mons, Belgium")
    assert result["street"] == "rue de nimy"
    assert result["house_number"] == "45"
    assert result["postcode"] == "7000"
    assert result["city"] == "mons"


def test_address_with_accent():
    result = parse_address("Chaussée de Binche 120, 7000 Mons, Belgium")
    assert result["street"] == "chaussee de binche"
    assert result["house_number"] == "120"
    assert result["postcode"] == "7000"


def test_address_with_slash_number():
    result = parse_address("Rue de la Station 25/1, 7060 Soignies, Belgium")
    assert result["house_number"] == "25/1"
    assert result["postcode"] == "7060"


def test_address_with_no_number():
    result = parse_address("Grand'Place, 7000 Mons, Belgium")
    assert result["postcode"] == "7000"
    assert result["city"] == "mons"


def test_address_with_letter_suffix():
    result = parse_address("Rue Example 12A, 7000 Mons, Belgium")
    assert result["house_number"] == "12A"
    assert result["postcode"] == "7000"


def test_empty_address():
    result = parse_address("")
    assert result["street"] == ""
    assert result["postcode"] == ""


def test_address_only_postcode_city():
    result = parse_address("7000 Mons, Belgium")
    assert result["postcode"] == "7000"
    assert result["city"] == "mons"
