"""Two ways to repair a question before searching.

multi-query  ask it in several ways, search with each, fuse the lists
HyDE         write a pretend answer and search for passages that look like it

Both cost a model call before the search even begins, and both can make a precise question worse.
"""

from kit import TEXTS, model, nearest, show
from pydantic import BaseModel


class Queries(BaseModel):
    queries: list[str]


def fuse(lists, k=60):
    points = {}
    for ranked in lists:
        for position, i in enumerate(ranked, start=1):
            points[i] = points.get(i, 0) + 1 / (k + position)
    return sorted(points, key=points.get, reverse=True)


question = "Will you pay me back for a massage at the hotel?"
show(question, nearest(question, TEXTS), marks=[8])

out = model("Write 3 short search queries with the same meaning, in the formal words a company travel policy would use.", question, Queries)
queries = out.queries if out else ["spa services reimbursement", "personal services not reimbursed", "travel policy excluded expenses"]
print("\n  asked in other words:", *queries, sep="\n    - ")
show("Multi-query", fuse([nearest(q, TEXTS, 5) for q in [question, *queries]])[:3], marks=[8])

pretend = model("Write one sentence that a company travel policy could contain and that would answer this.", question) or \
    "The company does not reimburse personal services such as spa treatments or massages during business travel."
print(f"\n  pretend answer: {pretend[:170]}")
show("HyDE", nearest(pretend, TEXTS), marks=[8])

print("\nCompare the lists. New wording only helps when it lands on the words the document uses, and often it does not.")
print("When does it hurt? In our test of 39 questions, HyDE was the only strategy that could not explain error E-417.")
print("A pretend answer invents a meaning for the code, and the search follows the invention. Avoid HyDE for ids, codes and exact numbers.")
