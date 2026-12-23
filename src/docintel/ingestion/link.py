"""Stage 4, link: connect documents that change each other.

A contract is not the whole truth once an amendment exists, and a 2025 policy is wrong once the 2026 one
arrives. We store those links as rows, which gives us a small knowledge graph without a graph database.
Linking runs from both sides, because we cannot know which file will be uploaded first.
"""

from __future__ import annotations

from ..db import Tx

SAME_SUPPLIER = """
    insert into links (tenant_id, from_id, to_id, kind)
    select d.tenant_id, d.id, c.id, %(kind)s
    from documents d join documents c on lower(c.supplier) = lower(d.supplier) and c.doc_type = 'contract'
    where d.doc_type = %(doc_type)s and d.supplier <> '' and (d.id = %(id)s::uuid or c.id = %(id)s::uuid)
    on conflict do nothing
"""


def link_document(tx: Tx, document_id: str) -> None:
    tx.all("delete from links where from_id = %(id)s::uuid or to_id = %(id)s::uuid", id=document_id)
    tx.all(SAME_SUPPLIER, id=document_id, kind="amends", doc_type="amendment")
    tx.all(SAME_SUPPLIER, id=document_id, kind="billed_under", doc_type="invoice")

    # "Travel and Expense Policy 2026" replaces "Travel and Expense Policy 2025": same title once the year is gone.
    tx.all(
        """
        insert into links (tenant_id, from_id, to_id, kind)
        select n.tenant_id, n.id, o.id, 'replaces'
        from documents n join documents o
          on o.doc_type = 'policy' and n.doc_type = 'policy' and o.id <> n.id
         and regexp_replace(o.title, '\\d{4}', '') = regexp_replace(n.title, '\\d{4}', '')
         and substring(n.title from '\\d{4}') > substring(o.title from '\\d{4}')
        where n.id = %(id)s::uuid or o.id = %(id)s::uuid
        on conflict do nothing
        """, id=document_id)
    tx.all("""
        update documents d set current = not exists
            (select 1 from links l where l.to_id = d.id and l.kind = 'replaces')
        where d.doc_type = 'policy'
        """)
