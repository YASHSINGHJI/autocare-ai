from alembic import context

from backend.config import database_url
from backend.persistence.database import make_engine
from backend.persistence.models import Base

url = database_url()
if url is None:
    raise ValueError("Set DATABASE_URL before running migrations")


def include_name(name, kind, parents):
    return kind != "schema" or name == "autocare"


if context.is_offline_mode():
    context.configure(url=url, target_metadata=Base.metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()
else:
    engine = make_engine(url)
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=Base.metadata,
                          include_schemas=True, include_name=include_name)
        with context.begin_transaction():
            context.run_migrations()
