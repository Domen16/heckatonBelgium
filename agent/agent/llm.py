"""The only file that knows about model providers.

LiteLLM turns one call shape (OpenAI-style messages + tools) into whatever the provider
behind LLM_MODEL expects, so switching provider = editing .env, not code.
Every call is priced from .env and logged to llm_usage (the expenses layer).
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from decimal import Decimal

import litellm

litellm.drop_params = True  # silently drop params a model does not support (e.g. reasoning_effort on gpt-4o-mini)
litellm.suppress_debug_info = True

MODEL = os.environ.get("LLM_MODEL", "openai/gpt-5-nano")
PRICE_IN = Decimal(os.environ.get("LLM_PRICE_IN_PER_M", "0.05"))
PRICE_OUT = Decimal(os.environ.get("LLM_PRICE_OUT_PER_M", "0.40"))
MAX_TOKENS = int(os.environ.get("LLM_MAX_TOKENS", "500"))
MAX_STEPS = int(os.environ.get("LLM_MAX_STEPS", "4"))
DAILY_BUDGET = Decimal(os.environ.get("LLM_DAILY_BUDGET_USD", "0.50"))


@dataclass
class Usage:
    tokens_in: int
    tokens_out: int

    @property
    def cost(self) -> Decimal:
        return (self.tokens_in * PRICE_IN + self.tokens_out * PRICE_OUT) / Decimal(1_000_000)


def chat(messages: list[dict], tools: list[dict] | None = None, force_answer: bool = False,
         max_tokens: int | None = None):
    """One model call. Returns (assistant message as dict, Usage)."""
    extra = {"tools": tools, "tool_choice": "none" if force_answer else "auto"} if tools else {}
    resp = litellm.completion(
        model=MODEL,
        messages=messages,
        max_tokens=max_tokens or MAX_TOKENS,  # hard cap on output (incl. hidden reasoning) per call
        reasoning_effort="minimal",     # gpt-5 family: think as little as possible = fewer output tokens
        timeout=60,
        **extra,                        # no tools (e.g. the briefer): just write
    )
    msg = resp.choices[0].message
    out = {"role": "assistant", "content": msg.content or ""}
    if getattr(msg, "tool_calls", None):
        out["tool_calls"] = [
            {"id": tc.id, "type": "function",
             "function": {"name": tc.function.name, "arguments": tc.function.arguments or "{}"}}
            for tc in msg.tool_calls
        ]
    u = resp.usage
    return out, Usage(int(u.prompt_tokens or 0), int(u.completion_tokens or 0))
