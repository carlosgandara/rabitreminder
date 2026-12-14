import os
from pathlib import Path
from dotenv import load_dotenv
from sqlalchemy.engine import make_url


def load_local():
    if not os.getenv("DATABASE_URL") and not os.getenv("REQUIRE_EXISTING_DATABASE"):
        load_dotenv(Path(__file__).with_name(".env"), interpolate=False)


LOCAL_DATABASE = Path(__file__).resolve().with_name("reminder.db")


def database_uri(database_url):
    if not database_url:
        return f"sqlite:///{LOCAL_DATABASE.as_posix()}"
    url = make_url(database_url)
    if url.drivername in {"postgres", "postgresql", "postgresql+psycopg"}:
        return url.set(drivername="postgresql+psycopg2")
    return url
