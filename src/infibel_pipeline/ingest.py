"""Ingest Parquet file into ClickHouse with address parsing and name normalization."""

import logging

import polars as pl
from infibel_pipeline.db import get_client
from infibel_pipeline.normalize import normalize_name, parse_address

logger = logging.getLogger(__name__)


def run():
    logger.info("Reading parquet file...")
    df = pl.read_parquet("data/infibelpro_firms_mons.parquet")
    logger.info("Loaded %d firms", len(df))

    # Parse addresses
    logger.info("Parsing addresses...")
    addr_dtype = pl.Struct({
        "street": pl.String,
        "house_number": pl.String,
        "postcode": pl.String,
        "city": pl.String,
    })
    parsed = df["address"].map_elements(
        lambda a: parse_address(a), return_dtype=addr_dtype
    )
    df = df.with_columns(
        parsed.struct.field("street").alias("parsed_street"),
        parsed.struct.field("house_number").alias("parsed_house_number"),
        parsed.struct.field("postcode").alias("parsed_postcode"),
        parsed.struct.field("city").alias("parsed_city"),
    )

    # Normalize names
    logger.info("Normalizing names...")
    df = df.with_columns(
        df["company_name"].map_elements(normalize_name, return_dtype=pl.String).alias("normalized_name"),
        df["trade_name"].map_elements(normalize_name, return_dtype=pl.String).alias("normalized_trade"),
    )

    # Convert nace_alt_codes from list to list-of-string for ClickHouse
    # Polars should handle this natively

    # Insert into ClickHouse
    logger.info("Inserting into ClickHouse...")
    client = get_client()
    client.command("TRUNCATE TABLE infibel.firms_raw")

    # Convert to rows for clickhouse-connect
    columns = [
        "company_id", "company_name", "trade_name", "address",
        "nace_primary_code", "nace_primary_label", "nace_alt_codes",
        "legal_form", "status", "year_started", "employees_total",
        "parsed_street", "parsed_house_number", "parsed_postcode", "parsed_city",
        "normalized_name", "normalized_trade",
    ]

    rows = df.select(columns).rows()
    client.insert(
        table="firms_raw",
        data=rows,
        column_names=columns,
        database="infibel",
    )

    count = client.command("SELECT count() FROM infibel.firms_raw")
    logger.info("Done. %d firms in firms_raw", count)

    # Print address parse stats
    no_postcode = client.command(
        "SELECT count() FROM infibel.firms_raw WHERE parsed_postcode = ''"
    )
    no_street = client.command(
        "SELECT count() FROM infibel.firms_raw WHERE parsed_street = ''"
    )
    logger.info("Address parse: %d missing postcode, %d missing street", no_postcode, no_street)


if __name__ == "__main__":
    run()
