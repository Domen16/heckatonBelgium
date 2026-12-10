"""Polite, fenced HTTP for websites and APIs.

Every request names the domains it is allowed to touch (from the source's registry row).
A URL on any other host is refused before any network traffic. On top of that:
robots.txt is checked, requests to one host are spaced out, and the User-Agent is generic.
"""
from __future__ import annotations

import threading
import time
import urllib.robotparser
from urllib.parse import urlsplit

import requests

USER_AGENT = "market-radar-research-bot/0.1 (hackathon prototype)"

# Thread-safe: `collect` runs sources on different sites in parallel. Each thread has its own HTTP session and its own
# robots.txt exemption; the spacing per host is shared, and a lock per host keeps requests to one site one at a time.
_local = threading.local()
_robots: dict[str, urllib.robotparser.RobotFileParser] = {}
_last: dict[str, float] = {}
_guard = threading.Lock()
_host_locks: dict[str, threading.Lock] = {}


def _sess() -> requests.Session:
    s = getattr(_local, "session", None)
    if s is None:
        s = _local.session = requests.Session()
        s.headers["User-Agent"] = USER_AGENT
    return s


def _host_lock(host: str) -> threading.Lock:
    with _guard:
        return _host_locks.setdefault(host, threading.Lock())


class Disallowed(Exception):
    pass


def _robots_ok(url: str) -> bool:
    host = "{0.scheme}://{0.netloc}".format(urlsplit(url))
    if host not in _robots:
        rp = urllib.robotparser.RobotFileParser()
        r = _sess().get(host + "/robots.txt", timeout=20)
        rp.parse(r.text.splitlines() if r.ok else [])
        _robots[host] = rp
    return _robots[host].can_fetch(USER_AGENT, url)


def _exempt() -> str | None:
    return getattr(_local, "robots_exempt", None)


def set_robots_exempt(reason: str | None) -> None:
    """Skip robots.txt for the current source ONLY when its approved config says why
    (config key `robots_exempt_reason`, e.g. an official documented API). Being in the
    config means a person approved it and the approval log holds the reason."""
    _local.robots_exempt = reason or None
    if _local.robots_exempt:
        print(f"    note: robots.txt not applied, approved reason: {_local.robots_exempt}")


def check_domain(url: str, allowed_domains: list[str]) -> None:
    host = urlsplit(url).hostname or ""
    if host not in allowed_domains:
        raise Disallowed(f"{host} is not in this source's allowed_domains {allowed_domains}")


def get(url: str, *, allowed_domains: list[str], min_interval: float = 1.5,
        params: dict | None = None, check_robots: bool = True, headers: dict | None = None,
        timeout: float = 30) -> requests.Response:
    """headers: extra request headers (e.g. Accept for content negotiation); the User-Agent is never replaced."""
    check_domain(url, allowed_domains)                    # 1. the fence
    if check_robots and not _exempt() and not _robots_ok(url):   # 2. the site's wishes
        raise Disallowed(f"robots.txt disallows {url}")
    host = urlsplit(url).netloc                           # 3. be gentle: one request at a time per host, spaced
    extra = {k: v for k, v in (headers or {}).items() if k.lower() != "user-agent"}
    with _host_lock(host):
        wait = float(min_interval) - (time.monotonic() - _last.get(host, 0))
        if wait > 0:
            time.sleep(wait)
        try:
            r = _sess().get(url, params=params, timeout=timeout, headers=extra or None)
        finally:
            _last[host] = time.monotonic()
    r.raise_for_status()
    check_domain(r.url, allowed_domains)                  # a redirect may not leave the fence
    return r


def post_json(url: str, body: dict, *, allowed_domains: list[str], min_interval: float = 1.5) -> requests.Response:
    """A read-only search API that takes a JSON body (e.g. TED). Same fence, robots check and spacing as get()."""
    check_domain(url, allowed_domains)
    if not _exempt() and not _robots_ok(url):
        raise Disallowed(f"robots.txt disallows {url}")
    host = urlsplit(url).netloc
    with _host_lock(host):
        wait = float(min_interval) - (time.monotonic() - _last.get(host, 0))
        if wait > 0:
            time.sleep(wait)
        try:
            r = _sess().post(url, json=body, timeout=60)
        finally:
            _last[host] = time.monotonic()
    r.raise_for_status()
    check_domain(r.url, allowed_domains)
    return r
