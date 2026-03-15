"""Database configuration and startup helpers."""

import os
from pathlib import Path
from urllib.parse import quote_plus

from dotenv import load_dotenv
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import declarative_base, sessionmaker

try:
    from local_secrets import DATABASE_PASSWORD
except ImportError:
    DATABASE_PASSWORD = ""

BACKEND_DIR = Path(__file__).resolve().parent

for env_path in (BACKEND_DIR / ".env", BACKEND_DIR.parent / ".env"):
    if env_path.exists():
        load_dotenv(env_path, override=False)

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    (
        "postgresql+psycopg2://postgres"
        f":{quote_plus(DATABASE_PASSWORD)}" if DATABASE_PASSWORD else "postgresql+psycopg2://postgres"
    ) + "@localhost:5432/bankchatbot",
)

engine = create_engine(DATABASE_URL, pool_pre_ping=True)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def ensure_schema() -> None:
    """Apply a lightweight compatibility migration for older policy tables."""
    inspector = inspect(engine)
    if "Bank_Policies" not in inspector.get_table_names():
        return

    columns = {column["name"] for column in inspector.get_columns("Bank_Policies")}
    if "policy_topic" not in columns:
        with engine.begin() as connection:
            connection.execute(text('ALTER TABLE "Bank_Policies" ADD COLUMN policy_topic VARCHAR(100)'))


def init_database() -> None:
    """Create tables and surface a clearer error if Postgres is unavailable."""
    try:
        Base.metadata.create_all(bind=engine)
        ensure_schema()
    except OperationalError as exc:
        safe_url = make_url(DATABASE_URL).render_as_string(hide_password=True)
        raise RuntimeError(
            "Database startup failed for "
            f"{safe_url}. Update DATABASE_URL to match your local Postgres credentials. "
            "You can place the password in backend/local_secrets.py or set DATABASE_URL in backend/.env."
        ) from exc
