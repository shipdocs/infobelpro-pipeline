"""ClickHouse connection factory."""

import os
import re

import clickhouse_connect
from clickhouse_connect.driver.client import Client

__all__ = ["CLIENT_DB", "Client", "get_client", "table_name"]

CLIENT_HOST = os.environ.get("CLICKHOUSE_HOST", "localhost")
CLIENT_PORT = int(os.environ.get("CLICKHOUSE_PORT", "8123"))
CLIENT_DB = os.environ.get("CLICKHOUSE_DB", "infobel")
_IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def _validate_identifier(value: str, label: str) -> str:
    if not _IDENTIFIER.fullmatch(value):
        raise ValueError(f"Invalid ClickHouse {label}: {value!r}")
    return value


def table_name(name: str) -> str:
    """Return a validated, database-qualified table name."""
    return f"{_validate_identifier(CLIENT_DB, 'database')}.{_validate_identifier(name, 'table')}"


def get_client() -> Client:
    """Return a ClickHouse client.

    Connection parameters can be overridden via environment variables:
    CLICKHOUSE_HOST, CLICKHOUSE_PORT, CLICKHOUSE_DB.
    """
    return clickhouse_connect.get_client(
        host=CLIENT_HOST,
        port=CLIENT_PORT,
        database=CLIENT_DB,
    )
