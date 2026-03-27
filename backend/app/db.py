from contextlib import contextmanager

import psycopg2
from psycopg2.extras import RealDictCursor

from app.core.config import POSTGRES_CONFIG


def dict_from_row(row: dict | None) -> dict | None:
    return dict(row) if row else None


@contextmanager
def get_connection():
    connection = psycopg2.connect(**POSTGRES_CONFIG)
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def normalize_query(query: str) -> str:
    return query.replace('?', '%s')


def fetch_one(query: str, params: tuple = ()) -> dict | None:
    with get_connection() as connection:
        with connection.cursor(cursor_factory=RealDictCursor) as cursor:
            cursor.execute(normalize_query(query), params)
            row = cursor.fetchone()
    return dict_from_row(row)


def fetch_all(query: str, params: tuple = ()) -> list[dict]:
    with get_connection() as connection:
        with connection.cursor(cursor_factory=RealDictCursor) as cursor:
            cursor.execute(normalize_query(query), params)
            rows = cursor.fetchall()
    return [dict(row) for row in rows]


def execute(query: str, params: tuple = ()) -> int:
    with get_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(normalize_query(query), params)
            if cursor.description:
                row = cursor.fetchone()
                return int(row[0]) if row else 0
            return 0
