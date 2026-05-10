"""Ingest Parquet file into ClickHouse with address parsing and name normalization."""

import polars as pl
from infobel_pipeline.db import get_client
from infobel_pipeline.normalize import normalize_name, parse_address


def run():
    print("Reading parquet file...")
    df = pl.read_parquet("data/infobelpro_firms_mons.parquet")
    print(f"Loaded {len(df)} firms")

    # Parse addresses
    print("Parsing addresses...")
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
    print("Normalizing names...")
    df = df.with_columns(
        df["company_name"].map_elements(normalize_name, return_dtype=pl.String).alias("normalized_name"),
        df["trade_name"].map_elements(normalize_name, return_dtype=pl.String).alias("normalized_trade"),
    )

    # Convert nace_alt_codes from list to list-of-string for ClickHouse
    # Polars should handle this natively

    # Insert into ClickHouse
    print("Inserting into ClickHouse...")
    client = get_client()
    client.command("TRUNCATE TABLE infobel.firms_raw")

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
        database="infobel",
    )

    count = client.command("SELECT count() FROM infobel.firms_raw")
    print(f"Done. {count} firms in firms_raw")

    # Print address parse stats
    no_postcode = client.command(
        "SELECT count() FROM infobel.firms_raw WHERE parsed_postcode = ''"
    )
    no_street = client.command(
        "SELECT count() FROM infobel.firms_raw WHERE parsed_street = ''"
    )
    print(f"Address parse: {no_postcode} missing postcode, {no_street} missing street")


if __name__ == "__main__":
    run()
