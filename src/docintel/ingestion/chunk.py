"""Stage 3, chunk: cut the text into pieces that can be found and read on their own.

fixed   every N characters. Simple, and it cuts tables and clauses in half. Kept so we can compare.
smart   one section at a time, tables never split, and a header line that says which document it is from.
"""

from __future__ import annotations

import re

from ..domain import Chunk, Page

MAX_CHARS = 1100
OVERLAP = 150


def fixed_chunks(pages: list[Page], size: int = 500) -> list[Chunk]:
    out = []
    for page in pages:
        text = re.sub(r"\n+## ", "\n", "\n" + page.text).strip()
        for start in range(0, max(1, len(text)), size - 50):
            if piece := text[start:start + size].strip():
                out.append(Chunk(ordinal=len(out), page=page.number, text=piece, chunker="fixed"))
            if start + size >= len(text):
                break
    return out


def smart_chunks(pages: list[Page], context: str) -> list[Chunk]:
    out: list[Chunk] = []
    section, held, held_page = "", "", 1

    def flush() -> None:
        nonlocal held
        if held.strip():
            out.append(Chunk(ordinal=len(out), page=held_page, section=section, text=held.strip(), context=context))
        held = ""

    for page in pages:
        flush()                                   # a chunk never crosses a page, so its citation is always exact
        held_page = page.number
        for block in re.split(r"\n\n+", page.text):
            if block.startswith("## "):
                flush()
                section = block[3:].strip()
            elif len(held) + len(block) > MAX_CHARS and held:
                tail = "" if held.rstrip().endswith("|") else held[-OVERLAP:].split(" ", 1)[-1]
                flush()
                held = f"{tail}\n\n{block}" if tail and not block.startswith("|") else block
            else:
                held = f"{held}\n\n{block}" if held else block
    flush()
    return out
