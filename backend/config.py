import os
from zoneinfo import ZoneInfo

from sqlalchemy.engine import URL, make_url


def database_url() -> URL | None:
    value = os.getenv("DATABASE_URL")
    if not value:
        return None
    url = make_url(value)
    if url.drivername in {"postgres", "postgresql"}:
        url = url.set(drivername="postgresql+psycopg")
    if url.drivername != "postgresql+psycopg":
        raise ValueError("DATABASE_URL must point to PostgreSQL using psycopg")
    return url


def local_database_url() -> URL:
    url = database_url()
    if (
        url is None
        or url.host not in {"127.0.0.1", "::1"}
        or url.database != "autocare_local"
        or url.query
    ):
        raise ValueError("Fixtures require the loopback autocare_local database")
    return url


def service_timezone() -> ZoneInfo:
    return ZoneInfo(os.getenv("SERVICE_TIMEZONE", "Asia/Kolkata"))
