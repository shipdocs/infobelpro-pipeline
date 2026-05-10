"""Download Overture Maps data for the Mons/Soignies area and load into ClickHouse.

Uses the `overturemaps` CLI for efficient bbox-filtered downloads,
then processes with DuckDB to extract the fields we need.

Usage:
    uv run python -m infobel_pipeline.download
    DOWNLOAD_BUILDINGS=1 uv run python -m infobel_pipeline.download
"""

import logging
import os
import subprocess
import sys
import time

import duckdb
import polars as pl

from infobel_pipeline.db import CLIENT_DB, get_client, table_name
from infobel_pipeline.normalize import normalize_name, parse_address, remove_accents

logger = logging.getLogger(__name__)

OVERTURE_RELEASE = "2026-03-18.0"
BBOX = "3.79,50.31,4.26,50.76"
PLACES_RAW = "data/overture_places_raw.parquet"
ADDRESSES_RAW = "data/overture_addresses_raw.parquet"
BUILDINGS_RAW = "data/overture_buildings_raw.parquet"
PLACES_PROCESSED = "data/overture_places.parquet"
ADDRESSES_PROCESSED = "data/overture_addresses.parquet"
BUILDINGS_PROCESSED = "data/overture_buildings.parquet"
DOWNLOAD_BUILDINGS = os.environ.get("DOWNLOAD_BUILDINGS") == "1"

# Retry configuration for external CLI calls
_CLI_MAX_RETRIES = 3
_CLI_BACKOFF_SECONDS = 2


def _run_cli(args: list[str]) -> None:
    """Run the overturemaps CLI with retries."""
    cmd = [sys.executable, "-m", "overturemaps"] + args
    last_err = ""

    for attempt in range(1, _CLI_MAX_RETRIES + 1):
        logger.info("Running CLI (attempt %d/%d): %s", attempt, _CLI_MAX_RETRIES, " ".join(cmd))
        result = subprocess.run(cmd, capture_output=True, text=True)
        if result.returncode == 0:
            if result.stdout:
                logger.info(result.stdout)
            return
        last_err = result.stderr.strip()
        logger.warning("CLI attempt %d failed: %s", attempt, last_err)
        if attempt < _CLI_MAX_RETRIES:
            time.sleep(_CLI_BACKOFF_SECONDS * attempt)

    raise RuntimeError(f"overturemaps CLI failed after {_CLI_MAX_RETRIES} attempts: {last_err}")


def download_places_raw(bbox: str | None = None, release: str | None = None) -> None:
    bbox = bbox or BBOX
    release = release or OVERTURE_RELEASE
    if os.path.exists(PLACES_RAW):
        logger.info("Using cached %s", PLACES_RAW)
        return
    logger.info("Downloading Overture places (%s) via CLI...", release)
    _run_cli(
        [
            "download",
            "--bbox",
            bbox,
            "--type",
            "place",
            "-f",
            "geoparquet",
            "--release",
            release,
            "--output",
            PLACES_RAW,
        ]
    )


def download_addresses_raw(bbox: str | None = None, release: str | None = None) -> None:
    bbox = bbox or BBOX
    release = release or OVERTURE_RELEASE
    if os.path.exists(ADDRESSES_RAW):
        logger.info("Using cached %s", ADDRESSES_RAW)
        return
    logger.info("Downloading Overture addresses (%s) via CLI...", release)
    _run_cli(
        [
            "download",
            "--bbox",
            bbox,
            "--type",
            "address",
            "-f",
            "geoparquet",
            "--release",
            release,
            "--output",
            ADDRESSES_RAW,
        ]
    )


def download_buildings_raw(bbox: str | None = None, release: str | None = None) -> None:
    bbox = bbox or BBOX
    release = release or OVERTURE_RELEASE
    if os.path.exists(BUILDINGS_RAW):
        logger.info("Using cached %s", BUILDINGS_RAW)
        return
    logger.info("Downloading Overture buildings (%s) via CLI...", release)
    _run_cli(
        [
            "download",
            "--bbox",
            bbox,
            "--type",
            "building",
            "-f",
            "geoparquet",
            "--release",
            release,
            "--output",
            BUILDINGS_RAW,
        ]
    )


def _duckdb_query_parquet(
    con: duckdb.DuckDBPyConnection, query: str, parquet_path: str
) -> pl.DataFrame:
    """Execute a DuckDB query against a parquet file using parameterized queries."""
    return con.execute(query, [parquet_path]).pl()


def process_places() -> pl.DataFrame:
    """Extract and normalize fields from raw Overture places parquet."""
    if os.path.exists(PLACES_PROCESSED):
        logger.info("Loading cached %s", PLACES_PROCESSED)
        return pl.read_parquet(PLACES_PROCESSED)

    logger.info("Processing places...")
    con = duckdb.connect()
    try:
        con.execute("INSTALL spatial; LOAD spatial;")
        df = _duckdb_query_parquet(
            con,
            """
            SELECT
                id,
                COALESCE(names.primary, '') AS primary_name,
                COALESCE(categories.primary, '') AS category,
                COALESCE(confidence, 0) AS confidence,
                COALESCE(addresses[1].freeform, '') AS address_freeform,
                COALESCE(addresses[1].postcode, '') AS postcode,
                COALESCE(addresses[1].locality, '') AS locality,
                ST_X(geometry) AS lon,
                ST_Y(geometry) AS lat
            FROM read_parquet(?)
            """,
            PLACES_RAW,
        )
        logger.info("  %d places extracted", len(df))
        df.write_parquet(PLACES_PROCESSED)
        return df
    finally:
        con.close()


def process_addresses() -> pl.DataFrame:
    """Extract and normalize fields from raw Overture addresses parquet."""
    if os.path.exists(ADDRESSES_PROCESSED):
        logger.info("Loading cached %s", ADDRESSES_PROCESSED)
        return pl.read_parquet(ADDRESSES_PROCESSED)

    logger.info("Processing addresses...")
    con = duckdb.connect()
    try:
        con.execute("INSTALL spatial; LOAD spatial;")
        df = _duckdb_query_parquet(
            con,
            """
            SELECT
                id,
                COALESCE(street, '') AS street,
                COALESCE(number, '') AS house_number,
                COALESCE(postcode, '') AS postcode,
                COALESCE(postal_city, '') AS locality,
                ST_X(geometry) AS lon,
                ST_Y(geometry) AS lat
            FROM read_parquet(?)
            """,
            ADDRESSES_RAW,
        )
        logger.info("  %d addresses extracted", len(df))
        df.write_parquet(ADDRESSES_PROCESSED)
        return df
    finally:
        con.close()


def process_buildings() -> pl.DataFrame:
    """Extract building centroids from raw Overture buildings parquet.

    Stored for future polygon/centroid-matching extensions; not loaded
    into ClickHouse because the current matcher does not use buildings.
    """
    if os.path.exists(BUILDINGS_PROCESSED):
        logger.info("Loading cached %s", BUILDINGS_PROCESSED)
        return pl.read_parquet(BUILDINGS_PROCESSED)

    logger.info("Processing buildings...")
    con = duckdb.connect()
    try:
        con.execute("INSTALL spatial; LOAD spatial;")
        df = _duckdb_query_parquet(
            con,
            """
            SELECT
                id,
                COALESCE(names.primary, '') AS primary_name,
                COALESCE(addresses[1].postcode, '') AS postcode,
                COALESCE(addresses[1].locality, '') AS locality,
                ST_X(ST_Centroid(geometry)) AS lon,
                ST_Y(ST_Centroid(geometry)) AS lat
            FROM read_parquet(?)
            """,
            BUILDINGS_RAW,
        )
        logger.info("  %d buildings extracted", len(df))
        df.write_parquet(BUILDINGS_PROCESSED)
        return df
    finally:
        con.close()


def normalize_places(df: pl.DataFrame) -> pl.DataFrame:
    def parse_place_address(row: dict[str, object]) -> dict[str, str]:
        freeform = str(row.get("address_freeform") or "").strip()
        parsed = parse_address(freeform)
        if freeform and not parsed["street"]:
            postcode = str(row.get("postcode") or "").strip()
            locality = str(row.get("locality") or "").strip()
            parsed = parse_address(f"{freeform}, {postcode} {locality}, Belgium")
        return parsed

    parsed_dtype = pl.Struct(
        {
            "street": pl.String,
            "house_number": pl.String,
            "postcode": pl.String,
            "city": pl.String,
            "parse_quality": pl.String,
        }
    )
    parsed = pl.struct(["address_freeform", "postcode", "locality"]).map_elements(
        parse_place_address, return_dtype=parsed_dtype
    )
    df = df.with_columns(
        df["primary_name"]
        .fill_null("")
        .map_elements(normalize_name, return_dtype=pl.String)
        .alias("normalized_name"),
        df["address_freeform"]
        .fill_null("")
        .map_elements(
            lambda s: remove_accents(s.lower().strip()) if s else "",
            return_dtype=pl.String,
        )
        .alias("normalized_street"),
        df["category"].fill_null(""),
        df["confidence"].fill_null(0),
        df["postcode"].fill_null("").cast(pl.String),
        df["locality"].fill_null(""),
        parsed.alias("_parsed_address"),
    ).with_columns(
        pl.col("_parsed_address").struct.field("street").alias("parsed_street"),
        pl.col("_parsed_address").struct.field("house_number").alias("parsed_house_number"),
        pl.col("_parsed_address").struct.field("parse_quality").alias("address_parse_quality"),
    )
    return df.drop("_parsed_address")


def normalize_addresses(df: pl.DataFrame) -> pl.DataFrame:
    df = df.with_columns(
        df["street"]
        .fill_null("")
        .map_elements(
            lambda s: remove_accents(s.lower().strip()) if s else "",
            return_dtype=pl.String,
        )
        .alias("normalized_street"),
        df["postcode"].fill_null("").cast(pl.String),
        df["locality"].fill_null(""),
        df["house_number"].fill_null("").cast(pl.String),
    )
    return df


def load_into_clickhouse(places: pl.DataFrame, addresses: pl.DataFrame) -> None:
    client = get_client()
    client.command(
        f"ALTER TABLE {table_name('overture_places')} "
        "ADD COLUMN IF NOT EXISTS parsed_street String DEFAULT '' "
        "AFTER normalized_street"
    )
    client.command(
        f"ALTER TABLE {table_name('overture_places')} "
        "ADD COLUMN IF NOT EXISTS parsed_house_number String DEFAULT '' "
        "AFTER parsed_street"
    )
    client.command(
        f"ALTER TABLE {table_name('overture_places')} "
        "ADD COLUMN IF NOT EXISTS address_parse_quality LowCardinality(String) DEFAULT '' "
        "AFTER parsed_house_number"
    )
    client.command(f"TRUNCATE TABLE {table_name('overture_places')}")
    client.command(f"TRUNCATE TABLE {table_name('overture_addresses')}")

    logger.info("Loading places into ClickHouse...")
    place_cols = [
        "id",
        "primary_name",
        "category",
        "confidence",
        "address_freeform",
        "postcode",
        "locality",
        "lon",
        "lat",
        "normalized_name",
        "normalized_street",
        "parsed_street",
        "parsed_house_number",
        "address_parse_quality",
    ]
    client.insert(
        table="overture_places",
        data=places.select(place_cols).rows(),
        column_names=place_cols,
        database=CLIENT_DB,
    )
    count = client.command(f"SELECT count() FROM {table_name('overture_places')}")
    logger.info("  %d places loaded", count)

    logger.info("Loading addresses into ClickHouse...")
    addr_cols = ["id", "street", "house_number", "postcode", "locality", "lon", "lat"]
    batch_size = 50000
    total = len(addresses)
    for i in range(0, total, batch_size):
        batch = addresses.slice(i, batch_size)
        client.insert(
            table="overture_addresses",
            data=batch.select(addr_cols).rows(),
            column_names=addr_cols,
            database=CLIENT_DB,
        )
        logger.info("  Inserted %d/%d addresses", min(i + batch_size, total), total)

    count = client.command(f"SELECT count() FROM {table_name('overture_addresses')}")
    logger.info("  %d addresses loaded", count)


def run(config: object | None = None) -> None:
    bbox = getattr(config, "bbox", None) if config else None
    release = getattr(config, "release", None) if config else None
    try:
        download_places_raw(bbox=bbox, release=release)
        download_addresses_raw(bbox=bbox, release=release)

        places = process_places()
        addresses = process_addresses()
        buildings = None
        if DOWNLOAD_BUILDINGS:
            download_buildings_raw(bbox=bbox, release=release)
            buildings = process_buildings()

        places = normalize_places(places)
        addresses = normalize_addresses(addresses)

        load_into_clickhouse(places, addresses)
        if buildings is None:
            logger.info(
                "Buildings skipped; set DOWNLOAD_BUILDINGS=1 to cache them for future matching work"
            )
        else:
            logger.info(
                "Buildings cached to %s (%d rows) — not loaded into ClickHouse yet",
                BUILDINGS_PROCESSED,
                len(buildings),
            )
        logger.info("Overture download complete.")
    except Exception:
        logger.exception("Download stage failed")
        raise


if __name__ == "__main__":
    run()
