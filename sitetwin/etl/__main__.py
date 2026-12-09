import argparse
import logging
import time
from collections.abc import Callable

from sqlalchemy import Engine

from sitetwin.etl import db, demand, districts, facilities, metrics, pharmacies

log = logging.getLogger(__name__)


def run_schema(engine: Engine) -> None:
    with engine.begin() as conn:
        db.apply_schema(conn)


def run_districts(engine: Engine) -> None:
    with engine.begin() as conn:
        log.info("stored %d districts", districts.store_districts(conn))


# Steps run in this order; "metrics" needs the facilities loaded by the two before it.
STEPS: dict[str, Callable[[Engine], None]] = {
    "schema": run_schema,
    "districts": run_districts,
    "buildings": demand.run,
    "pharmacies": pharmacies.run,
    "transit": facilities.run_stops,
    "metrics": metrics.run,
}


def parse_args() -> list[str]:
    parser = argparse.ArgumentParser(prog="python -m sitetwin.etl", description="Run the ETL.")
    parser.add_argument(
        "steps", nargs="*", choices=list(STEPS), metavar="step", help=", ".join(STEPS)
    )
    return parser.parse_args().steps or list(STEPS)


def main() -> None:
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    chosen = parse_args()
    engine = db.engine()
    started = time.perf_counter()
    for name, step in STEPS.items():
        if name in chosen:
            step_started = time.perf_counter()
            step(engine)
            log.info("step %s finished in %.1f s", name, time.perf_counter() - step_started)
    log.info("ETL finished in %.1f s", time.perf_counter() - started)


if __name__ == "__main__":
    main()
