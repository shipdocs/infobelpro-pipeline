"""Tests for Overture normalization helpers."""

import polars as pl

from infobel_pipeline.download import normalize_places


def test_normalize_places_preparses_address_fields():
    df = pl.DataFrame(
        [
            {
                "id": "place-1",
                "primary_name": "Garage Central SA",
                "category": "commercial",
                "confidence": 0.9,
                "address_freeform": "Rue de Nimy 12",
                "postcode": "7000",
                "locality": "Mons",
                "lon": 3.95,
                "lat": 50.45,
            }
        ]
    )

    normalized = normalize_places(df)
    row = normalized.row(0, named=True)

    assert row["normalized_name"] == "garage central"
    assert row["parsed_street"] == "rue de nimy"
    assert row["parsed_house_number"] == "12"
    assert row["address_parse_quality"] == "full"
