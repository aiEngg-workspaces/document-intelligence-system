"""Text-to-SQL, with the safety in code and in the database, not in the prompt.

The model writes the query. Before it runs we parse it and allow only what we know:
one SELECT, our four tables, ordinary functions. Then it runs as a read-only role, with a time limit.

Why a list of allowed functions? Because of this harmless-looking query:

    select set_config('app.tenant_id', 'osterly', true), * from invoices

It is a SELECT on an allowed table, and it switches off the wall between two companies.
"""

from __future__ import annotations

import sqlglot
from sqlglot import exp

from ..db import Database

TABLES = {"invoices", "invoice_lines", "contracts", "contract_prices"}
FUNCTIONS = {"to_char", "date_trunc", "initcap", "percentile_cont"}      # anything sqlglot has no name for must be listed here
MAX_ROWS = 50

SCHEMA = """invoices(document, supplier, invoice_number, po_number, invoice_date date, due_date date, surcharge numeric, total numeric, status)
invoice_lines(supplier, invoice_number, invoice_date date, description, quantity numeric, unit_price numeric, amount numeric)
contracts(document, supplier, effective_date text, term_months int, notice_days int, payment_days int, liability_cap_usd numeric, governing_law)
contract_prices(supplier, item, unit, price numeric, valid_from date, valid_until date)  -- amendments included
Text is written the way the supplier wrote it, so match one distinctive word: description ilike '%bearing%'
Join invoice_lines l to contract_prices p on supplier and: l.description ilike p.item || '%' and l.invoice_date >= p.valid_from and l.invoice_date < p.valid_until"""


class UnsafeQuery(ValueError):
    pass


def check_sql(sql: str) -> str:
    try:
        statements = [s for s in sqlglot.parse(sql, read="postgres") if s is not None]
    except sqlglot.errors.ParseError as e:
        raise UnsafeQuery(f"This is not valid SQL: {str(e).splitlines()[0]}") from e
    if len(statements) != 1 or not isinstance(statements[0], exp.Select | exp.SetOperation):
        raise UnsafeQuery("Only a single SELECT is allowed")
    tree = statements[0]
    if tree.find(exp.Insert, exp.Update, exp.Delete, exp.Into, exp.Command, exp.Lock):
        raise UnsafeQuery("The query may only read")
    named_here = {cte.alias.lower() for cte in tree.find_all(exp.CTE)}
    for table in tree.find_all(exp.Table):
        if table.db or table.catalog or table.name.lower() not in TABLES | named_here:
            raise UnsafeQuery(f"Unknown table '{table.sql()}'. Use only: {', '.join(sorted(TABLES))}")
    for f in tree.find_all(exp.Anonymous):
        if f.name.lower() not in FUNCTIONS:
            raise UnsafeQuery(f"The function '{f.name}' is not allowed")
    return f"select * from ({tree.sql(dialect='postgres')}) as answer limit {MAX_ROWS}"


def run_sql(db: Database, tenant_id: str, sql: str) -> list[dict]:
    safe = check_sql(sql).replace("%", "%%")
    with db.tenant(tenant_id) as tx:
        tx.all("set local role docintel_reader")            # until the end of this transaction
        tx.all("set local statement_timeout = '3s'")
        tx.all("set local transaction_read_only = on")
        return tx.all(safe, _=None)
