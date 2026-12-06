"""Offline self-test of the Sources agent's judgement (no database, no web):
  python -m collector.selftest_health"""
import datetime as dt

from .health import _judge

NOW = dt.datetime(2026, 12, 6, 12, tzinfo=dt.timezone.utc)
SRC = {"schedule": "daily"}


def s(**kw):
    base = {"last_ok_at": NOW - dt.timedelta(hours=5), "failures_in_row": 0, "last_error": None,
            "new_items_7d": 4, "items_total": 40, "newest_item_at": NOW - dt.timedelta(days=1)}
    return {**base, **kw}


CASES = [
    ("fresh daily source", SRC, s(), None, "ok"),
    ("daily source, last ok 2 days ago", SRC, s(last_ok_at=NOW - dt.timedelta(days=2)), None, "stale"),
    ("manual source never runs late", {"schedule": "manual"}, s(last_ok_at=NOW - dt.timedelta(days=30)), None, "ok"),
    ("approved, never collected", SRC, s(last_ok_at=None), None, "stale"),
    ("one failed run is a warning", SRC, s(failures_in_row=1, last_error="Timeout"), None, "ok"),
    ("two failed runs in a row", SRC, s(failures_in_row=2, last_error="HTTP 500"), None, "failing"),
    ("feed answers but is empty (drift)", SRC, s(), {"robots": "allowed", "http": 200, "items": 0}, "failing"),
    ("robots.txt now says no", SRC, s(), {"robots": "disallowed", "items": None}, "blocked"),
    ("HTTP 403 means no", SRC, s(), {"robots": "allowed", "http": 403, "items": None, "error": "403"}, "blocked"),
    ("blocked beats failing", SRC, s(failures_in_row=3, last_error="403"), {"robots": "allowed", "http": 403,
                                                                             "items": None}, "blocked"),
]


def main() -> int:
    bad = 0
    for name, src, st, probe, want in CASES:
        got, reasons = _judge(src, st, probe, NOW)
        ok = got == want
        bad += not ok
        print(f"{'PASS' if ok else 'FAIL'}  {name:38} -> {got:8} {reasons[0][:70] if reasons else ''}")
    print(f"\n{len(CASES) - bad}/{len(CASES)} passed")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
