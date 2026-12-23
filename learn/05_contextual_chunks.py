"""Contextual retrieval: a chunk must say what it is about.

"Either party may terminate this Agreement by giving at least 90 days' written notice." Which agreement? The passage does not say,
so search cannot know. The fix costs one line: put the document's name on top of every chunk before you embed it.
"""

from kit import LIBRARY, TEXTS, nearest, show

question = "How much notice do we need to give Brightwell?"
show("Plain chunks", nearest(question, TEXTS), marks=[1])

with_context = [f"{document}, page {page}. {text}" for document, page, text in LIBRARY]
show("Chunks that say where they come from", nearest(question, with_context), with_context, marks=[1])

print("\nAnthropic measured this idea with a sentence written by a model for every chunk: failed searches fell from 5.7% to 3.7%.")
print("We build the line from the fields we already extracted, so it is free.  Source: anthropic.com/engineering/contextual-retrieval")
