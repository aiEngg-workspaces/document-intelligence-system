"""The database door. Every query runs inside a transaction that belongs to exactly one tenant.

Postgres row-level security reads app.tenant_id and hides every other company's rows, so a query that
forgets its WHERE clause still cannot leak. See protect() in migrations/001_documents.sql.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, Protocol
from uuid import UUID

import psycopg
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

MIGRATIONS = Path(__file__).parent / "migrations"


class Tx(Protocol):
    def all(self, sql: str, **params: Any) -> list[dict]: ...
    def one(self, sql: str, **params: Any) -> dict | None: ...


class Database(Protocol):
    def tenant(self, tenant_id: str): ...      # a transaction that sees one company's rows
    def system(self): ...                      # shared tables only: queue, budget, rate limits


def clean(value: Any) -> Any:
    """Plain JSON types only, so both database drivers return the same thing."""
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, datetime | date):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    return value


def as_json(value: Any) -> Any:
    return json.loads(value) if isinstance(value, str) else value


def vector(values: list[float]) -> str:
    return "[" + ",".join(f"{v:.6f}" for v in values) + "]"


class PostgresTx:
    def __init__(self, conn: psycopg.Connection):
        self.conn = conn

    def all(self, sql: str, **params: Any) -> list[dict]:
        cur = self.conn.execute(sql, params or None)
        if cur.description is None:
            return []
        return [{k: clean(v) for k, v in row.items()} for row in cur.fetchall()]

    def one(self, sql: str, **params: Any) -> dict | None:
        rows = self.all(sql, **params)
        return rows[0] if rows else None


def iam_connection(region: str) -> type[psycopg.Connection]:
    """A connection class that signs in to Aurora with a fresh 15-minute IAM token instead of a password."""

    class IamConnection(psycopg.Connection):
        @classmethod
        def connect(cls, conninfo: str = "", **kwargs):
            from .adapters.aws import database_token

            c = psycopg.conninfo.conninfo_to_dict(conninfo)
            token = database_token(c["host"], int(c.get("port", 5432)), c["user"], region)
            return super().connect(conninfo, password=token, **kwargs)

    return IamConnection


class PostgresDatabase:
    def __init__(self, url: str, size: int = 12, iam_region: str = ""):
        """On AWS (iam_region set) idle connections are given back quickly, so that Aurora can go to sleep."""
        on_aws = bool(iam_region)
        self.pool = ConnectionPool(
            url, min_size=0 if on_aws else 1, max_size=size, open=True, max_idle=20 if on_aws else 600, timeout=60,
            connection_class=iam_connection(iam_region) if on_aws else psycopg.Connection,
            check=ConnectionPool.check_connection if on_aws else None, kwargs={"row_factory": dict_row})

    @contextmanager
    def tenant(self, tenant_id: str) -> Iterator[PostgresTx]:
        with self.pool.connection() as conn, conn.transaction():
            conn.execute("select set_config('app.tenant_id', %s, true)", (tenant_id,))  # true = this transaction only
            yield PostgresTx(conn)

    @contextmanager
    def system(self) -> Iterator[PostgresTx]:
        with self.pool.connection() as conn, conn.transaction():
            yield PostgresTx(conn)

    def close(self) -> None:
        self.pool.close()


def migration_files() -> list[Path]:
    return sorted(MIGRATIONS.glob("*.sql"))


def migrate(admin_url: str, embed_dim: int, iam_region: str = "") -> list[str]:
    """Apply the numbered SQL files that have not run yet, in order."""
    applied = []
    connect = iam_connection(iam_region).connect if iam_region else psycopg.connect
    with connect(admin_url, autocommit=True) as conn:
        conn.execute("create table if not exists schema_migrations (name text primary key, applied_at timestamptz default now())")
        done = {r[0] for r in conn.execute("select name from schema_migrations")}
        for f in migration_files():
            if f.name in done:
                continue
            with conn.transaction():
                conn.execute(f.read_text().replace("{{EMBED_DIM}}", str(embed_dim)))
                conn.execute("insert into schema_migrations (name) values (%s)", (f.name,))
            applied.append(f.name)
    return applied
