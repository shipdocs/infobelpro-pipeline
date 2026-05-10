"""Tests for name normalization."""

from infobel_pipeline.normalize import normalize_name


def test_strips_legal_suffixes():
    assert normalize_name("Dupont SA") == "dupont"
    assert normalize_name("ABC SPRL") == "abc"
    assert normalize_name("XYZ BVBA") == "xyz"


def test_handles_accents():
    assert normalize_name("Café Éléphant") == "cafe elephant"


def test_lowercases():
    assert normalize_name("SOME COMPANY NAME") == "some company name"


def test_strips_belgian_legal_forms():
    assert "naamloze vennootschap" not in normalize_name("TEST naamloze vennootschap")
    assert "besloten vennootschap" not in normalize_name("TEST besloten vennootschap")
    assert "asbl" not in normalize_name("TEST ASBL")


def test_handles_empty():
    assert normalize_name("") == ""
    assert normalize_name(None) == ""


def test_strips_punctuation():
    result = normalize_name("A & B - C")
    assert "&" not in result
    assert "-" not in result


def test_preserves_organizational_descriptors():
    # These are NOT legal suffixes — they're part of the entity name
    assert "ville" in normalize_name("Ville de Mons")
    assert "cpas" in normalize_name("CPAS de Mons")
    assert "commune" in normalize_name("Commune de Soignies")
