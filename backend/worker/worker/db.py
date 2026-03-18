import os
from contextlib import contextmanager
from typing import Any, Iterator

import psycopg


def _db_dsn() -> str:
    return os.environ.get("DATABASE_URL", "postgresql://mailflow:mailflow@db:5432/mailflow")


@contextmanager
def get_conn() -> Iterator[psycopg.Connection[Any]]:
    conn = psycopg.connect(_db_dsn(), autocommit=False)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

