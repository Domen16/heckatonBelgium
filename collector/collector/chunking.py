"""Split a document into overlapping chunks of ~1000 characters on sentence boundaries.

Why chunks: an embedding summarises its whole input in one vector, so a 20-page text
would blur into "something about energy". Small chunks keep each vector specific,
and search can return just the paragraph that matters.
Why overlap: a fact that straddles a boundary still appears whole in one chunk.
"""
from __future__ import annotations

import re

TARGET = 1000   # characters (~250 tokens; e5 reads up to 512)
OVERLAP = 150

_SENT = re.compile(r"(?<=[.!?])\s+|\n+")


def chunk(text: str) -> list[str]:
    sentences = [s.strip() for s in _SENT.split(text) if s.strip()]
    chunks, cur = [], ""
    for s in sentences:
        while len(s) > TARGET:                       # one giant "sentence": hard split
            if cur:
                chunks.append(cur)
                cur = ""
            chunks.append(s[:TARGET])
            s = s[TARGET - OVERLAP:]
        if cur and len(cur) + len(s) + 1 > TARGET:
            chunks.append(cur)
            cur = cur[-OVERLAP:].split(" ", 1)[-1]   # carry the tail over, from a word boundary
        cur = f"{cur} {s}".strip()
    if cur:
        chunks.append(cur)
    return chunks
