"""Run the full infibel_pipeline: download -> ingest -> match -> summary."""

import importlib
import logging
import sys

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger(__name__)

STAGES = [
    ("download", "infibel_pipeline.download"),
    ("ingest", "infibel_pipeline.ingest"),
    ("match", "infibel_pipeline.match"),
    ("summary", "infibel_pipeline.summary"),
]


def main() -> None:
    for name, module_path in STAGES:
        log.info("=== %s ===", name)
        importlib.import_module(module_path).run()
    log.info("pipeline complete")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        log.info("interrupted")
        sys.exit(130)
