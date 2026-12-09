"""Shared HTTP client: honest User-Agent, retries with backoff on 429/5xx, secrets kept out of errors."""
from __future__ import annotations

import logging
import re
import time
from urllib.parse import urlencode, urlsplit

import httpx

from . import config

log = logging.getLogger(__name__)

_client = httpx.Client(
    headers={"User-Agent": config.USER_AGENT, "Accept-Encoding": "gzip"},
    timeout=httpx.Timeout(180.0, connect=20.0),
    follow_redirects=True,
)

_SECRET_PARAMS = {"securitytoken", "token", "apikey", "api_key", "key"}


class FetchError(RuntimeError):
    pass


def _safe_url(url: str, params: dict | None) -> str:
    """URL for logs and error messages, with secret query parameters masked."""
    shown = {k: ("***" if k.lower() in _SECRET_PARAMS else v) for k, v in (params or {}).items()}
    base = urlsplit(url)._replace(query="").geturl()
    return f"{base}?{urlencode(shown)}" if shown else base


def _retry_after(r: httpx.Response) -> float | None:
    try:
        return float(r.headers.get("Retry-After", ""))
    except ValueError:
        return None


def get(url: str, params: dict | None = None, *, retries: int = 4, backoff: float = 5.0) -> httpx.Response:
    safe = _safe_url(url, params)
    for attempt in range(retries + 1):
        try:
            r = _client.get(url, params=params)
        except httpx.TransportError as e:
            if attempt == retries:
                raise FetchError(f"network error for {safe}: {type(e).__name__}") from None
            time.sleep(backoff * 2**attempt)
            continue
        if r.status_code == 429 or r.status_code >= 500:
            if attempt == retries:
                raise FetchError(f"HTTP {r.status_code} for {safe} after {retries + 1} attempts")
            wait = min(_retry_after(r) or backoff * 2**attempt, 180)
            log.info("HTTP %s from %s, retrying in %.0fs", r.status_code, urlsplit(url).netloc, wait)
            time.sleep(wait)
            continue
        if r.status_code >= 400:
            text = r.text
            for k, v in (params or {}).items():
                if k.lower() in _SECRET_PARAMS and v:
                    text = text.replace(str(v), "***")
            m = re.search(r"<text>([^<]*)</text>", text)   # ENTSO-E explains errors in an acknowledgement document
            body = f": {(m.group(1) if m else text)[:300]}"
            raise FetchError(f"HTTP {r.status_code} for {safe}{body}")
        return r
    raise FetchError(f"unreachable for {safe}")
