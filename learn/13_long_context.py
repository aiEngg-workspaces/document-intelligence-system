"""No RAG at all: give the model everything. When is that the better design?"""

PAGES, TOKENS_PER_PAGE, PRICE = 33, 450, 0.10          # our sample library; dollars per 1 million input tokens (a small model, Dec 2026)
WINDOW = 1_000_000                                     # what a large model can read at once

print(f"{'library':>14}{'tokens to read':>18}{'cost per question':>20}{'10,000 questions':>19}   fits in one prompt?")
for pages in (PAGES, 500, 2_000, 100_000):
    tokens = pages * TOKENS_PER_PAGE
    cost = tokens * PRICE / 1e6
    print(f"{pages:>8,} pages{tokens:>18,}{cost:>20.4f}{'$' + format(cost * 10_000, ',.0f'):>19}   {'yes' if tokens < WINDOW else 'NO'}")

rag = 5 * 250 * PRICE / 1e6
print(f"\nRAG reads 5 chunks, whatever the size of the library: {rag:.5f} dollars per question, ${rag * 10_000:,.2f} for 10,000.")
print("For 33 pages, skip RAG. It is simpler and it scored well in our test. At 2,000 pages RAG is far cheaper. At 100,000 it is the only choice.")
