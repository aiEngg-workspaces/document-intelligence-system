"""Graph RAG: follow the links between documents.

Search finds the contract, which says 60 days. The amendment that changed it to 90 is a different document, and nothing in the
question mentions it. A link does.

This is the small version: a few typed links between documents. The large version (Microsoft's GraphRAG) lets a model extract
people, places and relations from all the text. It answers "what are the themes across everything?" and costs far more to build.
"""

from kit import LIBRARY, nearest, show

LINKS = {"Calder Freight amendment": ("amends", "Calder Freight contract"), "Travel policy 2026": ("replaces", "Travel policy 2025")}

question = "Calder Freight contract: how can either party terminate the agreement?"
with_context = [f"{document}, page {page}. {text}" for document, page, text in LIBRARY]
found = nearest(question, with_context, k=1)
show("Search alone", found)

for i in list(found):
    for source, (kind, target) in LINKS.items():
        if target == LIBRARY[i][0]:
            print(f"\n  link: {source} --{kind}--> {target}")
            found += [j for j, (document, _, _) in enumerate(LIBRARY) if document == source and j not in found]
show("After following the links", found, marks=[4])
print("\nWithout the link, the answer is 60 days: well written, with a correct citation, and wrong since 1 July 2026.")
