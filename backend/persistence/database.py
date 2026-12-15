from sqlalchemy import create_engine
from sqlalchemy.engine import URL


def make_engine(url: URL):
    return create_engine(
        url,
        hide_parameters=True,
        pool_pre_ping=True,
        connect_args={"connect_timeout": 3},
    )
