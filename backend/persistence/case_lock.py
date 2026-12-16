from contextlib import contextmanager
from uuid import UUID

from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

_LOCK_KEY = "hashtextextended(:case_key, 0)"


def _key(case_id: UUID) -> dict[str, str]:
    return {"case_key": f"autocare-case:{case_id}"}


def lock_command(db: Session, case_id: UUID) -> None:
    db.execute(text(f"SELECT pg_advisory_xact_lock({_LOCK_KEY})"), _key(case_id))


@contextmanager
def dispatch_lock(engine: Engine, case_id: UUID):
    # Session locks survive transaction commit. Hold this connection until dispatch finishes.
    with engine.connect() as connection:
        acquired = connection.scalar(text(f"SELECT pg_try_advisory_lock({_LOCK_KEY})"), _key(case_id))
        connection.commit()
        try:
            yield connection if acquired else None
        finally:
            if acquired and not connection.invalidated:
                try:
                    connection.rollback()
                    connection.execute(text(f"SELECT pg_advisory_unlock({_LOCK_KEY})"), _key(case_id))
                    connection.commit()
                except Exception:
                    connection.invalidate()
                    raise
