"""Transactional, checksummed migrations. Never imports or deletes legacy saves."""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import re
import sys
import time

import psycopg
from psycopg import sql

SCHEMA_VERSION = 6
MIGRATIONS = Path(__file__).with_name("migrations")
DEFAULT_SCHEMA = "joust"
ADVISORY_LOCK = 298001


class MigrationError(RuntimeError):
    pass


def migration_files():
    result = []
    for path in sorted(MIGRATIONS.glob("*.sql")):
        match = re.fullmatch(r"(\d{4})_[a-z0-9_]+\.sql", path.name)
        if not match:
            raise MigrationError("Invalid migration filename")
        raw = path.read_bytes()
        result.append((int(match[1]), hashlib.sha256(raw).hexdigest(), raw.decode("utf-8")))
    if [row[0] for row in result] != list(range(1, SCHEMA_VERSION + 1)):
        raise MigrationError("Missing or unexpected migration version")
    return result


def _disposable_gate(conn,schema):
    tables=[r[0] for r in conn.execute(
        "SELECT tablename FROM pg_tables WHERE schemaname=%s ORDER BY tablename",(schema,))]
    if tables:
        conn.execute(sql.SQL("LOCK TABLE {} IN SHARE ROW EXCLUSIVE MODE").format(
            sql.SQL(",").join(sql.Identifier(schema,t) for t in tables)))
    if "admin_audit" in tables and conn.execute(
        "SELECT 1 FROM admin_audit WHERE action='disposable_qa_authorized' AND actor_id IS NULL AND subject_id IS NULL").fetchone():
        return False
    for table in tables:
        if table in ("schema_migrations","realms"):
            continue
        if conn.execute(sql.SQL("SELECT 1 FROM {} LIMIT 1").format(sql.Identifier(schema,table))).fetchone():
            raise MigrationError("Disposable QA requires an unused database or prior QA authorization")
    return True


def migrate(dsn: str, *, schema: str = DEFAULT_SCHEMA, disposable_qa: bool = False) -> int:
    if not re.fullmatch(r"[a-z][a-z0-9_]{0,62}", schema):
        raise MigrationError("Invalid database schema")
    files = migration_files()
    with psycopg.connect(dsn, connect_timeout=5) as conn:
        # Connection context is the transaction: DDL and ledger commit together.
        conn.execute("SET LOCAL lock_timeout = '15s'")
        conn.execute("SET LOCAL statement_timeout = '30s'")
        conn.execute("SELECT pg_advisory_xact_lock(%s)", (ADVISORY_LOCK,))
        conn.execute(sql.SQL("CREATE SCHEMA IF NOT EXISTS {}").format(sql.Identifier(schema)))
        conn.execute(sql.SQL("SET LOCAL search_path TO {}, pg_catalog").format(sql.Identifier(schema)))
        conn.execute("""CREATE TABLE IF NOT EXISTS schema_migrations (
            version integer PRIMARY KEY, checksum text NOT NULL,
            applied_at timestamptz NOT NULL DEFAULT now())""")
        applied = dict(conn.execute("SELECT version, checksum FROM schema_migrations").fetchall())
        expected = {version: digest for version, digest, _ in files}
        if set(applied) != set(range(1, len(applied) + 1)):
            raise MigrationError("Migration ledger has gaps")
        if any(expected.get(version) != digest for version, digest in applied.items()):
            raise MigrationError("Unknown or changed applied migration")
        mark_qa = _disposable_gate(conn,schema) if disposable_qa else False
        for version, digest, body in files:
            if version not in applied:
                conn.execute(body)
                conn.execute("INSERT INTO schema_migrations(version, checksum) VALUES (%s, %s)",
                             (version, digest))
        if mark_qa:
            conn.execute("INSERT INTO admin_audit(action) VALUES ('disposable_qa_authorized')")
    return SCHEMA_VERSION


def initialize(dsn: str, *, attempts: int = 6, disposable_qa: bool = False) -> int:
    # Retry connection/startup failures only; bad schema or SQL fails closed.
    for attempt in range(attempts):
        try:
            return migrate(dsn, disposable_qa=True) if disposable_qa else migrate(dsn)
        except psycopg.OperationalError as exc:
            if attempt + 1 == attempts:
                raise MigrationError("Database unavailable") from None
            time.sleep(2)
    raise MigrationError("Database unavailable")


def main():
    dsn = os.environ.get("DATABASE_URL")
    if not dsn:
        print("DATABASE_URL required", file=sys.stderr)
        return 1
    try:
        version = initialize(dsn)
    except Exception as exc:
        # Never include DSNs, SQL parameters or connection error messages in logs.
        print(f"Database initialization failed ({type(exc).__name__})", file=sys.stderr)
        return 1
    print(f"PostgreSQL schema version={version}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
