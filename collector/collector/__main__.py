"""Command line.

  python -m collector collect <due|group|all|ids>  collect approved sources (the ONLY way data comes in)
  python -m collector validate [ids]          check source configs ($0, no web)
  python -m collector registry list           see all sources and their status
  python -m collector registry show <id>      one source, its settings and approval history
  python -m collector registry propose ...    add a new source (starts as proposed)
  python -m collector registry approve|reject|disable|reopen <id> --by NAME --reason TEXT

The old `elia` and `docs` commands are gone on purpose: they fetched without approval.
"""
from __future__ import annotations

import argparse
import sys

from . import collect, registry


def main() -> int:
    p = argparse.ArgumentParser(prog="collector")
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("collect", help="collect approved sources")
    c.add_argument("target", nargs="+",
                   help="due | market | regulation | companies | news | all | registry ids (see collect.py)")
    c.add_argument("--force", action="store_true", help="due / a group: ignore the schedule, take every approved source")
    c.add_argument("--full", action="store_true", help="re-read pages already stored (default: skip them)")
    c.add_argument("--workers", type=int, default=6, help="sites collected at the same time (default 6, 1 = in turn)")
    c.set_defaults(func=collect.run)
    registry.add_parser(sub)
    from . import validate
    validate.add_parser(sub)
    from . import company, datasets, detect, entsoe, gridintel, health, json_series, markets, onboard, outages, ted, users, watch
    onboard.add_parser(sub)
    detect.add_parser(sub)
    watch.add_parser(sub)
    users.add_parser(sub)
    company.add_parser(sub)
    health.add_parser(sub)
    markets.add_parser(sub)
    datasets.add_parser(sub)
    ted.add_parser(sub)
    outages.add_parser(sub)
    gridintel.add_parser(sub)
    json_series.add_parser(sub)
    entsoe.add_parser(sub)
    from . import capacity
    capacity.add_parser(sub)
    args = p.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
