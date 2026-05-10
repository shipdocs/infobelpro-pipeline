"""Ingest Parquet file into ClickHouse with address parsing and name normalization."""

import logging
from pathlib import Path

import polars as pl

from infobel_pipeline.db import CLIENT_DB, get_client, table_name
from infobel_pipeline.normalize import normalize_name, parse_address

logger = logging.getLogger(__name__)

INPUT_PATH = Path("data/infobelpro_firms_mons.parquet")


def _run(config: object | None = None) -> None:
    input_path = INPUT_PATH
    if config is not None:
        input_path = Path(getattr(config, "input_path", input_path))
    if not input_path.exists():
        raise FileNotFoundError(f"Input file not found: {input_path}")

    logger.info("Reading parquet file...")
    df = pl.read_parquet(str(input_path))
    logger.info("Loaded %d firms", len(df))

    # Parse addresses
    logger.info("Parsing addresses...")
    addr_dtype = pl.Struct(
        {
            "street": pl.String,
            "house_number": pl.String,
            "postcode": pl.String,
            "city": pl.String,
            "parse_quality": pl.String,
        }
    )
    parsed = df["address"].map_elements(lambda a: parse_address(a), return_dtype=addr_dtype)
    df = df.with_columns(
        parsed.struct.field("street").alias("parsed_street"),
        parsed.struct.field("house_number").alias("parsed_house_number"),
        parsed.struct.field("postcode").alias("parsed_postcode"),
        parsed.struct.field("city").alias("parsed_city"),
        parsed.struct.field("parse_quality").alias("address_parse_quality"),
    )

    # Normalize names
    logger.info("Normalizing names...")
    df = df.with_columns(
        df["company_name"]
        .map_elements(normalize_name, return_dtype=pl.String)
        .alias("normalized_name"),
        df["trade_name"]
        .map_elements(normalize_name, return_dtype=pl.String)
        .alias("normalized_trade"),
    )

    # Insert into ClickHouse
    logger.info("Inserting into ClickHouse...")
    client = get_client()
    client.command(
        f"ALTER TABLE {table_name('firms_raw')} "
        "ADD COLUMN IF NOT EXISTS address_parse_quality LowCardinality(String) DEFAULT '' "
        "AFTER parsed_city"
    )
    client.command(f"TRUNCATE TABLE {table_name('firms_raw')}")

    columns = [
        "company_id",
        "company_name",
        "trade_name",
        "address",
        "nace_primary_code",
        "nace_primary_label",
        "nace_alt_codes",
        "legal_form",
        "status",
        "year_started",
        "employees_total",
        "parsed_street",
        "parsed_house_number",
        "parsed_postcode",
        "parsed_city",
        "address_parse_quality",
        "normalized_name",
        "normalized_trade",
    ]

    rows = df.select(columns).rows()
    client.insert(
        table="firms_raw",
        data=rows,
        column_names=columns,
        database=CLIENT_DB,
    )

    count = client.command(f"SELECT count() FROM {table_name('firms_raw')}")
    logger.info("Done. %d firms in firms_raw", count)

    # Print address parse stats
    no_postcode = client.command(
        f"SELECT count() FROM {table_name('firms_raw')} WHERE parsed_postcode = ''"
    )
    no_street = client.command(
        f"SELECT count() FROM {table_name('firms_raw')} WHERE parsed_street = ''"
    )
    logger.info("Address parse: %d missing postcode, %d missing street", no_postcode, no_street)


def run(config: object | None = None) -> None:
    try:
        _run(config=config)
    except Exception:
        logger.exception("Ingest stage failed")
        raise


if __name__ == "__main__":
    run()
