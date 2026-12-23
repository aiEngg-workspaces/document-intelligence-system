"""Corrective RAG: check the search results before you answer from them.

search -> grade -> good enough? answer.  Not good enough? rewrite the question and search again, or say "I don't know".
"""

from kit import LIBRARY, TEXTS, model, nearest, need_model
from pydantic import BaseModel, Field

need_model()


class Grade(BaseModel):
    enough: bool = Field(description="Do the sources contain the answer?")
    better_query: str = Field(description="If not, a short search phrase in the formal words such a document would use")


def answer(question: str, tries: int = 2) -> str:
    query = question
    for attempt in range(1, tries + 1):
        sources = "\n".join(f"{LIBRARY[i][0]}: {TEXTS[i]}" for i in nearest(query, TEXTS, k=2))
        grade = model("Judge whether the sources answer the question.", f"Sources:\n{sources}\n\nQuestion: {question}", Grade)
        print(f"  try {attempt}: searched '{query}' -> {'enough' if grade.enough else 'not enough'}")
        if grade.enough:
            return model("Answer from the sources in one sentence.", f"{sources}\n\nQuestion: {question}")
        query = grade.better_query
    return "I could not find this in your documents."          # an honest end is part of the design


for q in ("Who signs off a bill of thirty thousand dollars?", "How many days of parental leave do we get?"):
    print(f"\n{q}")
    print("  ->", answer(q))
