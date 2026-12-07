"""Command line.

  python -m collector collect <id|all>        collect approved sources (the ONLY way data comes in)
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
    c.add_argument("target", help="a registry id, or 'all'")
    c.set_defaults(func=collect.run)
    registry.add_parser(sub)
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
    args = p.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
