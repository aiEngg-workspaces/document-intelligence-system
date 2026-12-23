"""SQL RAG: some questions are not in any passage. "How much did we spend?" is not written anywhere. It has to be added up.

Search returns the top 5 passages. A total needs all of them. So extract the fields once, store them as rows, and query the rows.
"""

import sqlite3

from kit import model

db = sqlite3.connect(":memory:")
db.execute("create table invoices (supplier text, number text, date text, total real)")
db.executemany("insert into invoices values (?, ?, ?, ?)", [
    ("Calder Freight", "INV-2071", "2026-09-12", 5294.70), ("Calder Freight", "INV-2098", "2026-10-09", 7646.40),
    ("Brightwell", "BW-88310", "2026-10-21", 29600.00), ("Brightwell", "BW-88342", "2026-11-03", 5916.00),
    ("Orrin", "OR-1190", "2026-11-01", 8400.00), ("Tessaly", "TSL-0447", "2026-11-15", 7606.00)])

question = "Which supplier has billed us the most, and how much?"
system = "Write one SQLite SELECT for the table invoices(supplier, number, date, total). Return only the SQL, no Markdown."
sql = model(system, question) or "select supplier, sum(total) as total from invoices group by supplier order by total desc limit 1"
print(f"{question}\n\n{sql}\n")

# Never run a model's SQL with write access. See src/docintel/agents/sql.py for what "safe" really takes.
if not sql.strip().lower().startswith("select"):
    raise SystemExit("Refused: only SELECT is allowed")
print("->", db.execute(sql).fetchall())
