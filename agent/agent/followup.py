"""Follow-up questions in a saved Ask conversation (Domen, 2026-12-09).

"And on 4 December?" cannot be routed or answered alone. Before the normal Ask path runs, ONE small call
(LLM_MODEL, no tools) rewrites the latest message into a standalone question, using the earlier turns.
The standalone question then goes through everything unchanged: routing, tools on approved data, the
citation check and the verifier. Earlier answers are context for the rewrite only, never evidence.
"""
from __future__ import annotations

import re

from . import llm

TURNS = 4            # earlier turns the rewrite sees
ANSWER_CHARS = 600   # of each earlier answer

PROMPT = """You turn the user's latest message in a conversation into ONE standalone question.
Use the earlier turns to fill in what the message leaves out: the metric, market, country, company,
date or period, and what "it", "that", "then", "the same" refer to. Keep the user's wording where you can.
If the message is already a standalone question, return it unchanged. If it is not about the earlier turns,
return it unchanged. Never answer it and never add facts. Reply with the question only, on one line."""


def _clean(text: str) -> str:
    text = re.sub(r"\s*\[(?:claim|source|doc)\s*:\s*\d+\]", "", text or "")
    return re.sub(r"\s+", " ", text).strip()[:ANSWER_CHARS]


def standalone(history: list[dict], question: str) -> tuple[str, llm.Usage]:
    """history: earlier turns, oldest first, as {"question", "answer"}. Returns (standalone question, usage)."""
    turns = "\n\n".join(f"USER: {h['question']}\nASSISTANT: {_clean(h.get('answer', ''))}"
                        for h in history[-TURNS:])
    msg, u = llm.chat([{"role": "system", "content": PROMPT},
                       {"role": "user", "content": f"EARLIER TURNS:\n{turns}\n\nLATEST MESSAGE: {question}"}],
                      max_tokens=400)
    out = re.sub(r"\s+", " ", (msg.get("content") or "")).strip().strip('"').strip()
    if not out or len(out) > 500:
        out = question                 # the rewrite failed: ask as typed
    return out, u
