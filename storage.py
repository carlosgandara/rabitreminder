"""Shared schema for private account databases. Initialize only by explicit command."""
import os
import sqlite3
from contextlib import closing
from pathlib import Path
from urllib.parse import urlsplit

from flask import current_app, g

SCHEMA = """
CREATE TABLE users(
 id INTEGER PRIMARY KEY, email TEXT UNIQUE NOT NULL, password TEXT NOT NULL,
 google_id TEXT UNIQUE, version INTEGER DEFAULT 1 NOT NULL, accepted BIGINT NOT NULL,
 policy TEXT NOT NULL, zone TEXT NOT NULL DEFAULT 'UTC');
CREATE TABLE tickets(
 digest TEXT PRIMARY KEY, email TEXT NOT NULL, purpose TEXT NOT NULL,
 expires BIGINT NOT NULL, version INTEGER NOT NULL);
CREATE TABLE attempts(bucket TEXT PRIMARY KEY, hits INTEGER NOT NULL, expires BIGINT NOT NULL);
CREATE TABLE reminders(
 id INTEGER PRIMARY KEY, owner INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 name TEXT NOT NULL, anchor TEXT NOT NULL, zone TEXT NOT NULL, cadence TEXT NOT NULL,
 days INTEGER NOT NULL, scheduled BIGINT NOT NULL, due BIGINT NOT NULL,
 state TEXT NOT NULL DEFAULT 'active', notified INTEGER NOT NULL DEFAULT 0,
 retry BIGINT NOT NULL DEFAULT 0, revision INTEGER NOT NULL DEFAULT 1);
CREATE TABLE events(
 id INTEGER PRIMARY KEY, reminder INTEGER NOT NULL REFERENCES reminders(id) ON DELETE CASCADE,
 occurred BIGINT NOT NULL, outcome TEXT NOT NULL, scheduled BIGINT NOT NULL);
CREATE INDEX reminder_owner ON reminders(owner,state,due);
CREATE INDEX delivery_due ON reminders(state,due,retry);
CREATE INDEX event_time ON events(reminder,occurred,id);
CREATE TABLE rr_schema(version INTEGER PRIMARY KEY);
INSERT INTO rr_schema VALUES(1);
"""


class Postgres:
    def __init__(self, url):
        import psycopg2
        from psycopg2.extras import DictCursor
        self.conn = psycopg2.connect(url, connect_timeout=10, cursor_factory=DictCursor)
        self.execute("SET LOCAL search_path TO rabbit_reminder")

    def execute(self, sql, args=()):
        cursor = self.conn.cursor()
        cursor.execute(sql.replace("?", "%s"), args)
        return cursor

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.conn.__exit__(*exc)

    def close(self):
        self.conn.close()


def connect(create=False):
    location = str(current_app.config["DATABASE"])
    if location.startswith(("postgres://", "postgresql://")):
        return Postgres(location)
    if location.startswith("sqlite:///"):
        location = location[10:]
    if "://" in location or Path(location).name in ("rabbitdot.db","weekly.db", "accounts.db"):
        raise RuntimeError("Choose a separate account database")
    path = Path(location).resolve()
    db = sqlite3.connect(path.as_uri() + ("?mode=rwc" if create else "?mode=rw"), uri=True)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    return db


def add_auth(db):
    from models import db as orm
    from sqlalchemy.schema import CreateTable, CreateIndex
    from sqlalchemy.dialects import sqlite, postgresql
    dialect = postgresql.dialect() if isinstance(db, Postgres) else sqlite.dialect()
    db.execute("ALTER TABLE users ADD COLUMN verified BOOLEAN NOT NULL DEFAULT TRUE")
    for table in orm.metadata.sorted_tables:
        if table.name != "users":
            db.execute(str(CreateTable(table).compile(dialect=dialect)))
            for index in table.indexes:
                db.execute(str(CreateIndex(index).compile(dialect=dialect)))


def setup():
    with closing(connect(create=True)) as db, db:
        sql = SCHEMA
        if isinstance(db, Postgres):
            db.execute("CREATE SCHEMA rabbit_reminder")
            sql = sql.replace("id INTEGER PRIMARY KEY", "id SERIAL PRIMARY KEY")
        else:
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table'").fetchone():
                raise RuntimeError("Initialization requires an empty database")
            sql = sql.replace("id INTEGER PRIMARY KEY", "id INTEGER PRIMARY KEY AUTOINCREMENT")
            db.execute("BEGIN IMMEDIATE")
        for statement in sql.split(";"):
            if statement.strip():
                db.execute(statement)
        add_auth(db)


def verify():
    with closing(connect()) as db, db:
        if not db.execute("SELECT 1 FROM rr_schema WHERE version=1").fetchone():
            raise RuntimeError("Rabbit Reminder schema unavailable")
        db.execute("SELECT verified FROM users LIMIT 0")
        for table in ("login_sessions","policy_acceptances","neon_identities","auth_attempts","account_tokens","users", "tickets", "attempts", "reminders", "events"):
            db.execute(f"SELECT 1 FROM {table} LIMIT 0")


def lock(db):
    if isinstance(db, Postgres):
        row = db.execute("SELECT version FROM users WHERE id=? FOR UPDATE", (g.uid,)).fetchone()
    else:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT version FROM users WHERE id=?", (g.uid,)).fetchone()
    if not row or row[0] != g.user["version"]:
        from flask import abort
        abort(403)


if __name__ == "__main__":
    import sys
    from config import load_local
    load_local()
    from flask import Flask
    app = Flask(__name__)
    app.config["DATABASE"] = os.environ.get("DATABASE_URL", "reminder.db")
    with app.app_context():
        if sys.argv[1:] == ["init"]:
            setup()
        if sys.argv[1:] == ["upgrade-auth"]:
            with closing(connect()) as db, db:
                if not isinstance(db, Postgres):
                    db.execute("BEGIN IMMEDIATE")
                add_auth(db)
        verify()
        print("Rabbit Reminder schema verified")
