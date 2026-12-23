"""RAG in its simplest form: find the closest passages, then answer only from them.

Question: "What does error E-417 mean?"
"""

from kit import LIBRARY, TEXTS, model, nearest, show

question = "What does error E-417 mean?"

# 1. Retrieve: which passages are closest in meaning?
found = nearest(question, TEXTS, k=3)
show(question, found)

# 2. Augment: put them in the prompt, with numbers so the model can cite them
sources = "\n".join(f"[{n}] {LIBRARY[i][0]}, page {LIBRARY[i][1]}: {TEXTS[i]}" for n, i in enumerate(found, start=1))
system = "Answer only from the sources. Cite them like [1]. If the answer is not there, say you could not find it."

# 3. Generate
print("\nAnswer:", model(system, f"{sources}\n\nQuestion: {question}") or "(set MODEL in .env to see the answer)")
print("\nThat is all RAG is. Everything after this lesson improves step 1, because a model cannot use a passage it never saw.")
