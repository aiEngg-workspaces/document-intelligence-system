"""Tests use a real Postgres (docker compose up -d) in a database of their own, and no paid model."""

import os
from pathlib import Path

import psycopg
import pytest

from docintel.config import Settings
from docintel.container import build
from docintel.db import migrate
from docintel.domain import User

ADMIN = os.environ.get("TEST_ADMIN_URL", "postgresql://postgres:postgres@localhost:5433/postgres")
TEST_DB = "docintel_test_" + os.environ.get("PYTEST_XDIST_WORKER", "0")      # tests run in parallel, each worker with its own database
SAMPLES = Path(__file__).parent.parent / "data" / "samples"

HALVERN = User(id="ana", tenant_id="halvern", role="reviewer")
OSTERLY = User(id="omar", tenant_id="osterly", role="reviewer")


def make_settings(tmp: Path, **changes) -> Settings:
    base = ADMIN.rsplit("/", 1)[0]
    app_url = f"{base.split('//')[0]}//docintel_app:app@{base.split('@')[1]}/{TEST_DB}"
    values = {"database_url": app_url, "admin_database_url": f"{base}/{TEST_DB}", "data_dir": tmp, "model": "offline",
              "embedder": "hash", "reranker": "none", "small_model": "", "fallback_model": "", "requests_per_minute": 1000}
    return Settings(_env_file=None, **{**values, **changes})


@pytest.fixture(scope="session")
def database(tmp_path_factory):
    with psycopg.connect(ADMIN, autocommit=True) as conn:
        conn.execute(f"drop database if exists {TEST_DB} with (force)")
        conn.execute(f"create database {TEST_DB}")
    migrate(make_settings(tmp_path_factory.mktemp("m")).admin_database_url, 384)


@pytest.fixture
def app(database, tmp_path):
    """An empty system."""
    a = build(make_settings(tmp_path))
    with psycopg.connect(a.settings.admin_database_url, autocommit=True) as conn:
        conn.execute("truncate documents, jobs, approvals, traces, answer_cache, buckets, spend cascade")
    yield a
    a.db.close()


def add(app, user: User, name: str) -> str:
    from docintel.cli import add_file

    return add_file(app, user, SAMPLES / name)


def drain(app) -> list[str]:
    results = []
    while (r := app.worker.run_once()) is not None:
        results.append(r)
    return results


@pytest.fixture
def library(app):
    """The documents most tests need."""
    for name in ("msa-calder-freight", "amendment-1-calder-freight", "msa-brightwell-components", "invoice-INV-2071",
                 "invoice-INV-2098", "invoice-BW-88342", "procurement-policy-2026", "travel-policy-2025", "travel-policy-2026",
                 "h200-arm-manual"):
        add(app, HALVERN, f"halvern/{name}.pdf")
    add(app, OSTERLY, "osterly/msa-calder-freight.pdf")
    assert set(drain(app)) == {"done"}
    return app
