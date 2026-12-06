from importlib.resources import files

from sqlalchemy import Connection, Engine, create_engine, text

from sitetwin.data import database_url

REGISTER_DATASET = text(
    """
    INSERT INTO datasets (name, source_url, license, fetched_at)
    VALUES (:name, :source_url, :license, now())
    ON CONFLICT (name) DO UPDATE
    SET source_url = EXCLUDED.source_url, license = EXCLUDED.license, fetched_at = now()
    RETURNING id
    """
)


def engine() -> Engine:
    return create_engine(database_url())


def apply_schema(conn: Connection) -> None:
    """Create the twin's tables and indexes if they do not exist."""
    conn.exec_driver_sql(files("sitetwin.etl").joinpath("schema.sql").read_text())


def register_dataset(conn: Connection, name: str, source_url: str, license: str) -> int:
    """Record where a dataset came from and when it was fetched; returns its id."""
    return conn.execute(
        REGISTER_DATASET, {"name": name, "source_url": source_url, "license": license}
    ).scalar_one()
