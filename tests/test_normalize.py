"""Tests for name and street normalization."""

from infobel_pipeline.match import normalize_street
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


# ---------------------------------------------------------------------------
# normalize_street tests (from infobel_pipeline.match)
# ---------------------------------------------------------------------------


def test_normalize_street_basic():
    assert normalize_street("Rue de Nimy") == "rue de nimy"


def test_normalize_street_with_accents():
    assert normalize_street("Chaussée de Binche") == "chaussee de binche"


def test_normalize_street_none():
    assert normalize_street(None) == ""


def test_normalize_street_empty():
    assert normalize_street("") == ""


def test_normalize_street_whitespace():
    """Leading/trailing whitespace is stripped; internal spacing is preserved as-is."""
    assert normalize_street("  Rue  de  Nimy  ") == "rue  de  nimy"
