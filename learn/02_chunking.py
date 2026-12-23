"""Chunking: the same page, cut in two ways. Bad cuts lose the answer before any search begins."""

PAGE = """## 5. Error codes

The controller shows a code when it stops the arm.

| Code | Meaning | What to do |
| E-409 | Emergency stop circuit open | Release every emergency stop, then press Reset |
| E-412 | Gripper pressure below 4.5 bar | Check the air supply |
| E-417 | Brake release failed on joint 1 | Do not move the arm by hand. Call service |

## 6. When the arm stops by itself

A machine that halts without a code has usually lost power to one phase."""


def fixed(text: str, size: int = 200) -> list[str]:
    """Cut every 200 characters, wherever that happens to be."""
    return [text[i:i + size] for i in range(0, len(text), size)]


def by_section(text: str) -> list[str]:
    """Cut where the author cut: at the headings. Tables stay whole."""
    return ["## " + part.strip() for part in text.split("## ") if part.strip()]


for name, chunks in (("Fixed size", fixed(PAGE)), ("By section", by_section(PAGE))):
    print(f"\n=== {name}: {len(chunks)} chunks")
    for c in chunks:
        if "E-417" in c or "Brake" in c:
            print(f"--- a chunk with E-417\n{c}")

print("\nLook at the fixed one: the row is cut, and the column names are gone. What does 'Call service' belong to?")
