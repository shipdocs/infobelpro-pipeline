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

import duckdb
import polars as pl

logger = logging.getLogger(__name__)
from infobel_pipeline.db import get_client
from infobel_pipeline.normalize import normalize_name, remove_accents


OVERTURE_RELEASE = "2026-03-18.0"
BBOX = "3.79,50.31,4.26,50.76"
PLACES_RAW = "data/overture_places_raw.parquet"
ADDRESSES_RAW = "data/overture_addresses_raw.parquet"
BUILDINGS_RAW = "data/overture_buildings_raw.parquet"
PLACES_PROCESSED = "data/overture_places.parquet"
ADDRESSES_PROCESSED = "data/overture_addresses.parquet"
BUILDINGS_PROCESSED = "data/overture_buildings.parquet"
DOWNLOAD_BUILDINGS = os.environ.get("DOWNLOAD_BUILDINGS") == "1"


def _run_cli(args: list[str]):
    result = subprocess.run(
        [sys.executable, "-m", "overturemaps"] + args,
        capture_output=True, text=True,
    )
    if result.returncode != 0:
        logger.error("CLI error: %s", result.stderr)
        raise RuntimeError(f"overturemaps CLI failed: {result.stderr}")
    logger.info(result.stdout)


def download_places_raw():
    if os.path.exists(PLACES_RAW):
        logger.info("Using cached %s", PLACES_RAW)
        return
    logger.info("Downloading Overture places (%s) via CLI...", OVERTURE_RELEASE)
    _run_cli(["download", "--bbox", BBOX, "--type", "place", "-f", "geoparquet", "--release", OVERTURE_RELEASE, "--output", PLACES_RAW])


def download_addresses_raw():
    if os.path.exists(ADDRESSES_RAW):
        logger.info("Using cached %s", ADDRESSES_RAW)
        return
    logger.info("Downloading Overture addresses (%s) via CLI...", OVERTURE_RELEASE)
    _run_cli(["download", "--bbox", BBOX, "--type", "address", "-f", "geoparquet", "--release", OVERTURE_RELEASE, "--output", ADDRESSES_RAW])


def download_buildings_raw():
    if os.path.exists(BUILDINGS_RAW):
        logger.info("Using cached %s", BUILDINGS_RAW)
        return
    logger.info("Downloading Overture buildings (%s) via CLI...", OVERTURE_RELEASE)
    _run_cli(["download", "--bbox", BBOX, "--type", "building", "-f", "geoparquet", "--release", OVERTURE_RELEASE, "--output", BUILDINGS_RAW])


def process_places() -> pl.DataFrame:
    """Extract and normalize fields from raw Overture places parquet."""
    if os.path.exists(PLACES_PROCESSED):
        logger.info("Loading cached %s", PLACES_PROCESSED)
        return pl.read_parquet(PLACES_PROCESSED)

    logger.info("Processing places...")
    con = duckdb.connect()
    con.execute("INSTALL spatial; LOAD spatial;")

    df = con.execute("""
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
    """, [PLACES_RAW]).pl()
    con.close()

    logger.info("  %d places extracted", len(df))
    df.write_parquet(PLACES_PROCESSED)
    return df


def process_addresses() -> pl.DataFrame:
    """Extract and normalize fields from raw Overture addresses parquet."""
    if os.path.exists(ADDRESSES_PROCESSED):
        logger.info("Loading cached %s", ADDRESSES_PROCESSED)
        return pl.read_parquet(ADDRESSES_PROCESSED)

    logger.info("Processing addresses...")
    con = duckdb.connect()
    con.execute("INSTALL spatial; LOAD spatial;")

    df = con.execute("""
        SELECT
            id,
            COALESCE(street, '') AS street,
            COALESCE(number, '') AS house_number,
            COALESCE(postcode, '') AS postcode,
            COALESCE(postal_city, '') AS locality,
            ST_X(geometry) AS lon,
            ST_Y(geometry) AS lat
        FROM read_parquet(?)
    """, [ADDRESSES_RAW]).pl()
    con.close()

    logger.info("  %d addresses extracted", len(df))
    df.write_parquet(ADDRESSES_PROCESSED)
    return df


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
    con.execute("INSTALL spatial; LOAD spatial;")

    df = con.execute("""
        SELECT
            id,
            COALESCE(names.primary, '') AS primary_name,
            COALESCE(addresses[1].postcode, '') AS postcode,
            COALESCE(addresses[1].locality, '') AS locality,
            ST_X(ST_Centroid(geometry)) AS lon,
            ST_Y(ST_Centroid(geometry)) AS lat
        FROM read_parquet(?)
    """, [BUILDINGS_RAW]).pl()
    con.close()

    logger.info("  %d buildings extracted", len(df))
    df.write_parquet(BUILDINGS_PROCESSED)
    return df


def normalize_places(df: pl.DataFrame) -> pl.DataFrame:
    df = df.with_columns(
        df["primary_name"].fill_null("").map_elements(normalize_name, return_dtype=pl.String).alias("normalized_name"),
        df["address_freeform"].fill_null("").map_elements(
            lambda s: remove_accents(s.lower().strip()) if s else "",
            return_dtype=pl.String,
        ).alias("normalized_street"),
        df["category"].fill_null(""),
        df["confidence"].fill_null(0),
        df["postcode"].fill_null("").cast(pl.String),
        df["locality"].fill_null(""),
    )
    return df


def normalize_addresses(df: pl.DataFrame) -> pl.DataFrame:
    df = df.with_columns(
        df["street"].fill_null("").map_elements(
            lambda s: remove_accents(s.lower().strip()) if s else "",
            return_dtype=pl.String,
        ).alias("normalized_street"),
        df["postcode"].fill_null("").cast(pl.String),
        df["locality"].fill_null(""),
        df["house_number"].fill_null("").cast(pl.String),
    )
    return df


def load_into_clickhouse(places: pl.DataFrame, addresses: pl.DataFrame):
    client = get_client()
    client.command("TRUNCATE TABLE infobel.overture_places")
    client.command("TRUNCATE TABLE infobel.overture_addresses")

    logger.info("Loading places into ClickHouse...")
    place_cols = [
        "id", "primary_name", "category", "confidence",
        "address_freeform", "postcode", "locality",
        "lon", "lat", "normalized_name", "normalized_street",
    ]
    client.insert(
        table="overture_places",
        data=places.select(place_cols).rows(),
        column_names=place_cols,
        database="infobel",
    )
    count = client.command("SELECT count() FROM infobel.overture_places")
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
            database="infobel",
        )
        logger.info("  Inserted %d/%d addresses", min(i + batch_size, total), total)

    count = client.command("SELECT count() FROM infobel.overture_addresses")
    logger.info("  %d addresses loaded", count)


def run():
    download_places_raw()
    download_addresses_raw()

    places = process_places()
    addresses = process_addresses()
    buildings = None
    if DOWNLOAD_BUILDINGS:
        download_buildings_raw()
        buildings = process_buildings()

    places = normalize_places(places)
    addresses = normalize_addresses(addresses)

    load_into_clickhouse(places, addresses)
    if buildings is None:
        logger.info("Buildings skipped; set DOWNLOAD_BUILDINGS=1 to cache them for future matching work")
    else:
        logger.info("Buildings cached to %s (%d rows) — not loaded into ClickHouse yet", BUILDINGS_PROCESSED, len(buildings))
    logger.info("Overture download complete.")


if __name__ == "__main__":
    run()
