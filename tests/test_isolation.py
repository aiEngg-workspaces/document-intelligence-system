"""The promise we can never break: one company never sees another's documents."""

import psycopg
import pytest


def test_the_database_hides_other_companies_even_without_a_where(library):
    with library.db.tenant("osterly") as tx:
        assert {r["tenant_id"] for r in tx.all("select tenant_id from chunks")} == {"osterly"}
    with library.db.system() as tx:
        assert tx.all("select * from documents") == []           # no tenant set means no rows, not all rows


def test_nobody_can_write_into_another_company(library):
    with pytest.raises(psycopg.errors.InsufficientPrivilege), library.db.tenant("osterly") as tx:
        tx.all("insert into documents (tenant_id, name, sha256, storage_key) values ('halvern', 'x', 'y', 'z')")
