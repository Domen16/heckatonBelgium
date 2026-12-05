"""One small interface over the hosted LLMs used by the writer and the chat assistant.

Two backends: Gemini (google-genai) and Claude (anthropic). Both do the same two things:
- json(): one call that must return an object matching a JSON schema;
- run_tools(): a tool-calling loop over read-only database tools, returning the final text.

The provider is picked by LLM_PROVIDER (auto | gemini | anthropic | none).
"""
from __future__ import annotations

import json
import logging
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Any, Callable

from .. import config

log = logging.getLogger(__name__)


class LLMError(RuntimeError):
    pass


@dataclass
class ToolSpec:
    name: str
    description: str
    parameters: dict           # JSON schema of the arguments
    fn: Callable[..., Any]


@dataclass
class Step:
    tool: str
    args: dict
    ms: int
    ok: bool
    summary: str = ""


@dataclass
class ToolRun:
    text: str
    steps: list[Step] = field(default_factory=list)


class _RateLimit:
    """At most n calls per rolling minute in this process; waits up to max_wait seconds for a slot."""

    def __init__(self, per_min: int):
        self.per_min, self.calls, self.lock = per_min, deque(), threading.Lock()

    def acquire(self, max_wait: float = 30.0) -> None:
        deadline = time.monotonic() + max_wait
        while True:
            with self.lock:
                now = time.monotonic()
                while self.calls and now - self.calls[0] > 60:
                    self.calls.popleft()
                if len(self.calls) < self.per_min:
                    self.calls.append(now)
                    return
                wait = 60 - (now - self.calls[0]) + 0.05
            if time.monotonic() + wait > deadline:
                raise LLMError(f"LLM rate limit reached ({self.per_min} calls/min); try again in a minute")
            time.sleep(min(wait, 2.0))


_limit = _RateLimit(config.LLM_MAX_CALLS_PER_MIN)


def _run_tool(spec: ToolSpec | None, name: str, args: dict, steps: list[Step]) -> tuple[Any, bool]:
    t0 = time.monotonic()
    if spec is None:
        out, ok = {"error": f"unknown tool {name}"}, False
    else:
        try:
            out, ok = spec.fn(**(args or {})), True
        except TypeError as e:
            out, ok = {"error": f"bad arguments: {e}"}, False
        except Exception as e:  # tools are read-only; report the failure to the model and carry on
            log.warning("tool %s failed: %s", name, e)
            out, ok = {"error": f"{type(e).__name__}: {e}"}, False
    n = len(out.get("results", [])) if isinstance(out, dict) and isinstance(out.get("results"), list) else None
    steps.append(Step(name, args or {}, int((time.monotonic() - t0) * 1000), ok,
                      f"{n} results" if n is not None else ("error" if not ok else "ok")))
    return out, ok


# ---------------------------------------------------------------- Gemini

class Gemini:
    name = "gemini"

    def __init__(self) -> None:
        from google import genai
        self.model = config.GEMINI_MODEL
        self.client = genai.Client(api_key=config.GEMINI_API_KEY)

    def json(self, system: str, prompt: str, schema: dict, max_tokens: int = 8000) -> dict:
        from google.genai import types
        _limit.acquire()
        try:
            resp = self.client.models.generate_content(
                model=self.model, contents=prompt,
                config=types.GenerateContentConfig(system_instruction=system, response_mime_type="application/json",
                                                   response_json_schema=schema, max_output_tokens=max_tokens))
        except Exception as e:
            raise LLMError(f"Gemini: {type(e).__name__}: {str(e)[:300]}") from None
        if not resp.text:
            raise LLMError("Gemini returned no text (blocked or empty)")
        return json.loads(resp.text)

    def run_tools(self, system: str, history: list[dict], tools: list[ToolSpec], max_steps: int = 8) -> ToolRun:
        from google.genai import types
        by_name = {t.name: t for t in tools}
        cfg = types.GenerateContentConfig(
            system_instruction=system,
            tools=[types.Tool(function_declarations=[
                types.FunctionDeclaration(name=t.name, description=t.description, parameters_json_schema=t.parameters)
                for t in tools])],
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True))
        contents = [types.Content(role="user" if m["role"] == "user" else "model", parts=[types.Part.from_text(text=m["content"])])
                    for m in history]
        steps: list[Step] = []
        for _ in range(max_steps + 1):
            _limit.acquire()
            try:
                resp = self.client.models.generate_content(model=self.model, contents=contents, config=cfg)
            except Exception as e:
                raise LLMError(f"Gemini: {type(e).__name__}: {str(e)[:300]}") from None
            calls = resp.function_calls or []
            if not calls:
                return ToolRun(resp.text or "", steps)
            if len(steps) >= max_steps * 2:
                break
            contents.append(resp.candidates[0].content)  # keeps thought signatures intact
            parts = []
            for c in calls:
                out, _ok = _run_tool(by_name.get(c.name), c.name, dict(c.args or {}), steps)
                parts.append(types.Part.from_function_response(name=c.name, response={"result": out}, id=c.id))
            contents.append(types.Content(role="user", parts=parts))
        raise LLMError("stopped after too many tool calls without an answer")


# ---------------------------------------------------------------- Claude

_FALLBACK_MODELS = {"claude-opus-5-5", "claude-opus-5", "claude-sonnet-5-5", "claude-fable-5-2", "claude-fable-5-1"}


class Claude:
    name = "anthropic"

    def __init__(self) -> None:
        import anthropic
        self.model = config.ANTHROPIC_MODEL
        # Explicit key in Docker; on a laptop the SDK also finds an `ant auth login` profile.
        self.client = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY or None)

    def _create(self, **kw):
        import anthropic
        _limit.acquire()
        extra = {}
        if self.model in _FALLBACK_MODELS:  # on a policy decline, the API retries on a fallback model in the same call
            extra = {"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"}
        output_config = {**kw.pop("output_config", {}), "effort": config.ANTHROPIC_EFFORT}
        try:
            resp = self.client.beta.messages.create(model=self.model, output_config=output_config, **extra, **kw)
        except anthropic.RateLimitError:
            raise LLMError("Claude: rate limited; try again shortly") from None
        except anthropic.APIStatusError as e:
            raise LLMError(f"Claude: HTTP {e.status_code}: {str(e.message)[:300]}") from None
        except anthropic.APIConnectionError as e:
            raise LLMError(f"Claude: connection error: {e}") from None
        if resp.stop_reason == "refusal":
            raise LLMError("Claude declined this request")
        return resp

    def json(self, system: str, prompt: str, schema: dict, max_tokens: int = 16000) -> dict:
        resp = self._create(max_tokens=max_tokens, system=system, messages=[{"role": "user", "content": prompt}],
                            output_config={"format": {"type": "json_schema", "schema": schema}})
        if resp.stop_reason == "max_tokens":
            raise LLMError("Claude: output cut off at max_tokens")
        text = "".join(b.text for b in resp.content if b.type == "text")
        return json.loads(text)

    def run_tools(self, system: str, history: list[dict], tools: list[ToolSpec], max_steps: int = 8) -> ToolRun:
        by_name = {t.name: t for t in tools}
        tool_defs = [{"name": t.name, "description": t.description, "input_schema": t.parameters} for t in tools]
        messages: list[dict] = [{"role": m["role"], "content": m["content"]} for m in history]
        steps: list[Step] = []
        for _ in range(max_steps + 1):
            resp = self._create(max_tokens=16000, system=system, messages=messages, tools=tool_defs)
            if resp.stop_reason != "tool_use":
                if resp.stop_reason == "max_tokens":
                    raise LLMError("Claude: answer cut off at max_tokens")
                return ToolRun("".join(b.text for b in resp.content if b.type == "text"), steps)
            messages.append({"role": "assistant", "content": resp.content})
            results = []
            for b in resp.content:
                if b.type == "tool_use":
                    out, ok = _run_tool(by_name.get(b.name), b.name, b.input if isinstance(b.input, dict) else {}, steps)
                    results.append({"type": "tool_result", "tool_use_id": b.id,
                                    "content": json.dumps(out, default=str, ensure_ascii=False), "is_error": not ok})
            messages.append({"role": "user", "content": results})  # all results of one turn in one message
        raise LLMError("stopped after too many tool calls without an answer")


# ---------------------------------------------------------------- selection

_provider = None
_provider_lock = threading.Lock()


def provider_name() -> str | None:
    p = config.LLM_PROVIDER
    if p == "gemini":
        return "gemini" if config.GEMINI_API_KEY else None
    if p == "anthropic":
        return "anthropic"
    if p == "auto":
        if config.GEMINI_API_KEY:
            return "gemini"
        if config.ANTHROPIC_API_KEY:
            return "anthropic"
    return None


def get():
    """The configured provider, or None when no LLM is configured (the app then runs facts-only)."""
    global _provider
    name = provider_name()
    if name is None:
        return None
    with _provider_lock:
        if _provider is None or _provider.name != name:
            _provider = Gemini() if name == "gemini" else Claude()
        return _provider


def describe() -> dict:
    name = provider_name()
    return {"provider": name,
            "model": config.GEMINI_MODEL if name == "gemini" else config.ANTHROPIC_MODEL if name == "anthropic" else None,
            "max_calls_per_min": config.LLM_MAX_CALLS_PER_MIN}
