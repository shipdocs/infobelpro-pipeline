"""Run the full infobel_pipeline: download -> ingest -> match -> summary."""

import argparse
import importlib
import logging
import sys

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)

log = logging.getLogger(__name__)

STAGES = [
    ("download", "infobel_pipeline.download"),
    ("ingest", "infobel_pipeline.ingest"),
    ("match", "infobel_pipeline.match"),
    ("summary", "infobel_pipeline.summary"),
]


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="InfobelPro company matching pipeline",
    )
    parser.add_argument(
        "--bbox",
        default="3.79,50.31,4.26,50.76",
        help="Bounding box for Overture download (default: %(default)s)",
    )
    parser.add_argument(
        "--release",
        default="2026-03-18.0",
        help="Overture release version (default: %(default)s)",
    )
    parser.add_argument(
        "--input",
        default="data/infobelpro_firms_mons.parquet",
        dest="input_path",
        help="Input parquet path (default: %(default)s)",
    )
    parser.add_argument(
        "--stage",
        choices=["download", "ingest", "match", "summary", "all"],
        default="all",
        help="Run a specific pipeline stage (default: %(default)s)",
    )
    parser.add_argument(
        "--db-host",
        default=None,
        help="ClickHouse host (overrides CLICKHOUSE_HOST env var)",
    )
    parser.add_argument(
        "--db-port",
        default=None,
        type=int,
        help="ClickHouse port (overrides CLICKHOUSE_PORT env var)",
    )
    parser.add_argument(
        "--db-name",
        default=None,
        help="ClickHouse database (overrides CLICKHOUSE_DB env var)",
    )
    return parser.parse_args(argv)


def _apply_db_overrides(args: argparse.Namespace) -> None:
    """Let CLI args override env vars for ClickHouse connection."""
    import infobel_pipeline.db as db

    if args.db_host is not None:
        db.CLIENT_HOST = args.db_host
    if args.db_port is not None:
        db.CLIENT_PORT = args.db_port
    if args.db_name is not None:
        db.CLIENT_DB = args.db_name


def main(argv: list[str] | None = None) -> None:
    args = _parse_args(argv)
    _apply_db_overrides(args)

    stages_to_run = (
        STAGES
        if args.stage == "all"
        else [(name, mod) for name, mod in STAGES if name == args.stage]
    )

    for name, module_path in stages_to_run:
        log.info("=== %s ===", name)
        mod = importlib.import_module(module_path)
        if name in ("download", "ingest"):
            mod.run(config=args)
        else:
            mod.run()
    log.info("pipeline complete")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        log.info("interrupted")
        sys.exit(130)
