"""Parent-child: search with small pieces, answer with big ones.

A small piece has one clear meaning, so it is easy to find. A big piece has the conditions around it, so it is safe to answer from.
"""

from kit import nearest

SECTIONS = {
    "Termination": ["Either party may end the agreement with 60 days' written notice.",
                    "This right does not apply during the first 6 months.",
                    "The Customer must pay for all work delivered before the end date."],
    "Payment": ["Invoices are due within 30 days.", "Late amounts accrue interest at 1.5% per month.", "Disputed amounts may be withheld."],
}
children = [(name, sentence) for name, sentences in SECTIONS.items() for sentence in sentences]
question = "Can we leave the contract with 60 days notice?"

best = children[nearest(question, [s for _, s in children], k=1)[0]]
print(f"Question: {question}\n\nThe child we found:\n  {best[1]}")
print(f"\nThe parent we give to the model ({best[0]}):\n  " + "\n  ".join(SECTIONS[best[0]]))
print("\nFrom the child alone, the answer is 'yes'. From the parent, it is 'yes, but not in the first 6 months'.")
