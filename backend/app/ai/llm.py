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
    model: str | None = None  # the model that answered (may be a fallback)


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


StepHook = Callable[[Step], None] | None


def _run_tool(spec: ToolSpec | None, name: str, args: dict, steps: list[Step], on_step: StepHook = None) -> tuple[Any, bool]:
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
    step = Step(name, args or {}, int((time.monotonic() - t0) * 1000), ok,
                f"{n} results" if n is not None else ((out.get("error") or "error") if not ok and isinstance(out, dict) else "ok"))
    if ok and isinstance(out, dict) and out.get("error"):
        step.ok, step.summary = False, str(out["error"])[:200]
    steps.append(step)
    if on_step:
        try:
            on_step(step)
        except Exception:  # a closed stream must not break the answer
            log.debug("on_step failed", exc_info=True)
    return out, ok


# ---------------------------------------------------------------- Gemini

def _short(e: Exception) -> str:
    code = getattr(e, "code", None)
    status = getattr(e, "status", None)
    return f"{code} {status}" if code else type(e).__name__


def _transport_errors() -> tuple[type, ...]:
    """Timeouts and connection errors: google-genai uses httpx2 (newer releases) or httpx."""
    out = []
    for mod in ("httpx2", "httpx"):
        try:
            out.append(__import__(mod).TransportError)
        except (ImportError, AttributeError):
            pass
    return tuple(out) or (OSError,)


class Gemini:
    """Gemini with a model chain: GEMINI_MODEL first, then GEMINI_FALLBACK_MODELS.

    A model that is overloaded (5xx), out of quota (429), missing (404) or too slow is skipped for a
    while and the call moves to the next model. Free-tier quotas are small (Gemini 3.8 Flash: 5 a
    minute, 20 a day), so the chain keeps the chat answering when the first model runs out.
    """
    name = "gemini"

    def __init__(self) -> None:
        from google import genai
        from google.genai import types
        self.model = config.GEMINI_MODEL
        self.models = [self.model] + [m for m in config.GEMINI_FALLBACK_MODELS if m != self.model]
        self._cool: dict[str, float] = {}  # model -> monotonic time until which it is skipped
        self._fails: dict[str, int] = {}   # consecutive failures; the pause doubles with each one (max 1 h)
        self.client = genai.Client(api_key=config.GEMINI_API_KEY, http_options=types.HttpOptions(
            timeout=config.GEMINI_TIMEOUT_S * 1000,
            # One quick retry on errors that fail fast. A timeout (504) is not retried: the next model is faster.
            retry_options=types.HttpRetryOptions(attempts=2, initial_delay=1.0, max_delay=3.0,
                                                 http_status_codes=[500, 502, 503])))

    def _chain(self) -> list[str]:
        now = time.monotonic()
        ready = [m for m in self.models if self._cool.get(m, 0.0) <= now]
        return ready or list(self.models)  # all cooling down: try them anyway

    def _skip(self, model: str, e: Exception) -> bool:
        """Note a failed call. True if the error is about this model (try the next one), False otherwise."""
        from google.genai import errors
        if isinstance(e, _transport_errors()):  # timeout or connection trouble
            pause = 300
        elif isinstance(e, errors.APIError) and e.code in (404, 429, 500, 502, 503, 504):
            text = str(e).lower()
            if e.code == 429:
                pause = 3600 if ("per day" in text or "perday" in text or "daily" in text) else 60
            else:
                pause = {404: 3600, 504: 300}.get(e.code, 30)
        else:
            return False
        n = self._fails[model] = self._fails.get(model, 0) + 1
        self._cool[model] = time.monotonic() + min(3600, pause * 2 ** (n - 1))
        return True

    def _with_fallback(self, attempt: Callable[[str], Any]) -> tuple[Any, str]:
        failures = []
        for model in self._chain():
            try:
                out = attempt(model)
                self._fails.pop(model, None)
                return out, model
            except LLMError:
                raise
            except Exception as e:
                if not self._skip(model, e):
                    raise LLMError(f"Gemini {model}: {type(e).__name__}: {str(e)[:300]}") from None
                failures.append(f"{model}: {_short(e)}")
                log.warning("Gemini %s failed (%s); trying the next model", model, _short(e))
        raise LLMError("Gemini is unavailable right now (" + "; ".join(failures) + "). Try again in a minute.")

    def _generate(self, model: str, contents, cfg):
        from google.genai import types
        _limit.acquire()
        # The last model in the chain has nothing to fall back to, so it gets twice the time.
        timeout = config.GEMINI_TIMEOUT_S * (2 if model == self.models[-1] else 1)
        cfg = cfg.model_copy(update={"http_options": types.HttpOptions(timeout=timeout * 1000)})
        t0 = time.monotonic()
        try:
            resp = self.client.models.generate_content(model=model, contents=contents, config=cfg)
        except Exception as e:
            log.info("gemini %s failed after %.1fs: %s", model, time.monotonic() - t0, _short(e))
            raise
        u = resp.usage_metadata
        log.info("gemini %s %.1fs in=%s thought=%s out=%s", model, time.monotonic() - t0,
                 getattr(u, "prompt_token_count", None), getattr(u, "thoughts_token_count", None),
                 getattr(u, "candidates_token_count", None))
        return resp

    def json(self, system: str, prompt: str, schema: dict, max_tokens: int = 8000, meta: dict | None = None) -> dict:
        from google.genai import types
        cfg = types.GenerateContentConfig(system_instruction=system, response_mime_type="application/json",
                                          response_json_schema=schema, max_output_tokens=max_tokens)
        text, model = self._with_fallback(lambda m: self._generate(m, prompt, cfg).text)
        if meta is not None:
            meta["model"] = model
        if not text:
            raise LLMError("Gemini returned no text (blocked or empty)")
        return json.loads(text)

    def run_tools(self, system: str, history: list[dict], tools: list[ToolSpec], max_steps: int = 8,
                  on_step: StepHook = None) -> ToolRun:
        from google.genai import types
        by_name = {t.name: t for t in tools}
        cfg = types.GenerateContentConfig(
            system_instruction=system,
            tools=[types.Tool(function_declarations=[
                types.FunctionDeclaration(name=t.name, description=t.description, parameters_json_schema=t.parameters)
                for t in tools])],
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True))

        def attempt(model: str) -> ToolRun:
            # A model change restarts the loop: thought signatures belong to the model that wrote them.
            contents = [types.Content(role="user" if m["role"] == "user" else "model",
                                      parts=[types.Part.from_text(text=m["content"])]) for m in history]
            steps: list[Step] = []
            if on_step:  # tells a live view that the loop (re)starts on this model
                on_step(Step("_model", {"model": model}, 0, True, ""))
            for _ in range(max_steps + 1):
                resp = self._generate(model, contents, cfg)
                calls = resp.function_calls or []
                if not calls:
                    return ToolRun(resp.text or "", steps, model)
                if len(steps) >= max_steps * 2:
                    break
                contents.append(resp.candidates[0].content)  # keeps thought signatures intact
                parts = []
                for c in calls:
                    out, _ok = _run_tool(by_name.get(c.name), c.name, dict(c.args or {}), steps, on_step)
                    parts.append(types.Part.from_function_response(name=c.name, response={"result": out}, id=c.id))
                contents.append(types.Content(role="user", parts=parts))
            raise LLMError("stopped after too many tool calls without an answer")

        return self._with_fallback(attempt)[0]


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

    def json(self, system: str, prompt: str, schema: dict, max_tokens: int = 16000, meta: dict | None = None) -> dict:
        resp = self._create(max_tokens=max_tokens, system=system, messages=[{"role": "user", "content": prompt}],
                            output_config={"format": {"type": "json_schema", "schema": schema}})
        if resp.stop_reason == "max_tokens":
            raise LLMError("Claude: output cut off at max_tokens")
        if meta is not None:
            meta["model"] = getattr(resp, "model", None) or self.model
        text = "".join(b.text for b in resp.content if b.type == "text")
        return json.loads(text)

    def run_tools(self, system: str, history: list[dict], tools: list[ToolSpec], max_steps: int = 8,
                  on_step: StepHook = None) -> ToolRun:
        by_name = {t.name: t for t in tools}
        tool_defs = [{"name": t.name, "description": t.description, "input_schema": t.parameters} for t in tools]
        messages: list[dict] = [{"role": m["role"], "content": m["content"]} for m in history]
        steps: list[Step] = []
        for _ in range(max_steps + 1):
            resp = self._create(max_tokens=16000, system=system, messages=messages, tools=tool_defs)
            if resp.stop_reason != "tool_use":
                if resp.stop_reason == "max_tokens":
                    raise LLMError("Claude: answer cut off at max_tokens")
                return ToolRun("".join(b.text for b in resp.content if b.type == "text"), steps,
                               getattr(resp, "model", None) or self.model)
            messages.append({"role": "assistant", "content": resp.content})
            results = []
            for b in resp.content:
                if b.type == "tool_use":
                    out, ok = _run_tool(by_name.get(b.name), b.name, b.input if isinstance(b.input, dict) else {}, steps, on_step)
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
            "fallback_models": config.GEMINI_FALLBACK_MODELS if name == "gemini" else [],
            "max_calls_per_min": config.LLM_MAX_CALLS_PER_MIN}
