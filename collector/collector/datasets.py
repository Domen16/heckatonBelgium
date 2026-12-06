"""Generic collector for published data tables (XLSX or CSV), driven by a declarative mapping. No model, $0.

A registry source of type 'custom' with config {"adapter": "dataset_table", ...} says:
  format          "xlsx" or "csv"
  url             the file, or
  discover        {"page": URL, "link_pattern": REGEX}: find the file's link on a page (the World Bank renames
                  the file's folder every month; the page always links the current one)
  sheet           xlsx sheet name
  header_row      1-based row with the column names; unit_row (optional) with the units
  first_data_row  1-based first data row
  period_column   1-based column with the period; period_format "YYYYMmm" (2026M11), "YYYY-MM" or "YYYY-MM-DD"
  subject         the claims' subject, e.g. "World Bank Pink Sheet"
  columns         {"column name": {"predicate": ..., "unit": ..., "unit_text": "($/mmbtu)"}}
  keep_last       store only the last N periods (default 36)
  updated_pattern regex over the top rows for the publication date ("Updated on (.+)")

Checks before anything is stored: every mapped column must exist (and its unit text, when given, must match),
so a changed layout stops the run with an error instead of storing wrong numbers. Cells that are not numbers
("…", "..", empty) are skipped. Each run stores one source row (the extracted table) and only new or revised
values as claims (store.save_fetch), so re-running is safe.

  python -m collector dataset dry-run <registry id> [--file PATH]    parse and show what WOULD be stored
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import io
import json
import os
import re
import sys
import zipfile
from xml.etree import ElementTree as ET

NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
      "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
      "pr": "http://schemas.openxmlformats.org/package/2006/relationships"}


# ------------------------------------------------------------------ reading (stdlib only)
def _col_index(ref: str) -> int:
    n = 0
    for ch in re.match(r"[A-Z]+", ref).group(0):
        n = n * 26 + ord(ch) - 64
    return n - 1


def xlsx_rows(data: bytes, sheet: str, max_rows: int | None = None) -> list[list]:
    """Rows of one sheet as lists of str / float / None. Plain zip + XML, no extra library."""
    z = zipfile.ZipFile(io.BytesIO(data))
    shared = []
    if "xl/sharedStrings.xml" in z.namelist():
        for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall("m:si", NS):
            shared.append("".join(t.text or "" for t in si.iter(f"{{{NS['m']}}}t")))
    wb = ET.fromstring(z.read("xl/workbook.xml"))
    rid = next((s.get(f"{{{NS['r']}}}id") for s in wb.find("m:sheets", NS) if s.get("name") == sheet), None)
    if rid is None:
        names = [s.get("name") for s in wb.find("m:sheets", NS)]
        raise ValueError(f"sheet {sheet!r} not found; the file has {names}")
    rels = ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
    target = next(r.get("Target") for r in rels.findall("pr:Relationship", NS) if r.get("Id") == rid)
    path = target.lstrip("/") if target.startswith("/") else "xl/" + target
    out: list[list] = []
    for row in ET.fromstring(z.read(path)).iter(f"{{{NS['m']}}}row"):
        cells: list = []
        for c in row.findall("m:c", NS):
            i = _col_index(c.get("r"))
            cells += [None] * (i - len(cells) + 1)
            t, v = c.get("t"), c.find("m:v", NS)
            if t == "s" and v is not None:
                cells[i] = shared[int(v.text)]
            elif t == "inlineStr":
                cells[i] = "".join(x.text or "" for x in c.iter(f"{{{NS['m']}}}t"))
            elif v is not None and v.text is not None:
                try:
                    cells[i] = float(v.text) if t in (None, "n") else v.text
                except ValueError:
                    cells[i] = v.text
        r = int(row.get("r", len(out) + 1))
        out += [[] for _ in range(r - 1 - len(out))]       # keep 1-based row numbers right
        out.append(cells)
        if max_rows and len(out) >= max_rows:
            break
    return out


def csv_rows(data: bytes) -> list[list]:
    text = data.decode("utf-8-sig", "replace")
    return [[(c if c != "" else None) for c in r] for r in csv.reader(io.StringIO(text))]


# ------------------------------------------------------------------ mapping (pure; easy to test)
def parse_period(v, fmt: str) -> dt.date | None:
    if v is None:
        return None
    s = str(v).strip()
    m = {"YYYYMmm": r"(\d{4})M(\d{2})$", "YYYY-MM": r"(\d{4})-(\d{2})$",
         "YYYY-MM-DD": r"(\d{4})-(\d{2})-(\d{2})$"}[fmt]
    g = re.match(m, s)
    if not g:
        return None
    y, mo = int(g.group(1)), int(g.group(2))
    return dt.date(y, mo, int(g.group(3)) if fmt == "YYYY-MM-DD" else 1)


def _num(v):
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, str):
        try:
            return float(v.replace(",", "").strip())
        except ValueError:
            return None
    return None


def extract(rows: list[list], cfg: dict) -> dict:
    """{records, claims, published_at, problems}. Problems that make the data untrustworthy raise ValueError."""
    def cell(r, c):
        row = rows[r - 1] if 0 < r <= len(rows) else []
        return row[c] if c < len(row) else None

    header = [(str(x).strip() if x is not None else None) for x in rows[cfg["header_row"] - 1]]
    units = rows[cfg["unit_row"] - 1] if cfg.get("unit_row") else []
    cols = {}
    for name, spec in cfg["columns"].items():
        if name not in header:
            raise ValueError(f"column {name!r} is not in the header row {cfg['header_row']}: layout changed?")
        i = header.index(name)
        if spec.get("unit_text") and (i >= len(units) or str(units[i]).strip() != spec["unit_text"]):
            raise ValueError(f"column {name!r}: unit is {units[i] if i < len(units) else None!r}, expected "
                             f"{spec['unit_text']!r}: layout changed?")
        cols[name] = (i, spec)
    published = None
    if cfg.get("updated_pattern"):
        for r in rows[: cfg["header_row"]]:
            for x in r:
                g = re.search(cfg["updated_pattern"], str(x or ""))
                if g:
                    try:
                        published = dt.datetime.strptime(g.group(1).strip(), "%B %d, %Y").replace(
                            tzinfo=dt.timezone.utc)
                    except ValueError:
                        pass
    pc = cfg["period_column"] - 1
    data = []
    for r in range(cfg["first_data_row"], len(rows) + 1):
        p = parse_period(cell(r, pc), cfg["period_format"])
        if p:
            data.append((p, r))
    data = data[-int(cfg.get("keep_last", 36)):]
    records, claims, skipped = [], [], 0
    for p, r in data:
        rec = {"period": str(cell(r, pc)).strip()}
        for name, (i, spec) in cols.items():
            v = _num(cell(r, i))
            rec[spec["predicate"]] = v
            if v is None:
                skipped += 1
                continue
            claims.append({"subject": cfg["subject"], "predicate": spec["predicate"],
                           "object_value": f"{v:g} {spec['unit']}", "value_num": v, "unit": spec["unit"],
                           "happened_at": dt.datetime.combine(p, dt.time(), dt.timezone.utc),
                           "qualifiers": {"dataset": cfg.get("dataset", "table"), "period": rec["period"],
                                          "column": name, "frequency": cfg.get("frequency", "month")}})
        records.append(rec)
    return {"records": records, "claims": claims, "published_at": published,
            "problems": [f"{skipped} empty or non-numeric cells skipped"] if skipped else []}


# ------------------------------------------------------------------ fetching (fenced, robots-checked)
def file_url(src: dict) -> str:
    from bs4 import BeautifulSoup
    from urllib.parse import urljoin

    from . import web

    cfg = src["config"]
    if cfg.get("discover"):
        page = cfg["discover"]["page"]
        html = web.get(page, allowed_domains=src["allowed_domains"], min_interval=src["min_interval_s"]).text
        pat = re.compile(cfg["discover"]["link_pattern"])
        for a in BeautifulSoup(html, "html.parser").find_all("a", href=True):
            u = urljoin(page, a["href"])
            if pat.search(u):
                web.check_domain(u, src["allowed_domains"])
                return u
        if not cfg.get("url"):
            raise ValueError(f"no link matching {pat.pattern!r} on {page}")
    return cfg["url"]


def fetch(src: dict) -> tuple[str, bytes]:
    from . import web
    url = file_url(src)
    return url, web.get(url, allowed_domains=src["allowed_domains"], min_interval=src["min_interval_s"]).content


def table(src: dict, data: bytes) -> dict:
    cfg = src["config"]
    rows = xlsx_rows(data, cfg["sheet"]) if cfg.get("format", "xlsx") == "xlsx" else csv_rows(data)
    return extract(rows, cfg)


def collect(conn, src: dict) -> tuple[int, int]:
    """The 'dataset_table' adapter for collect.py (runs only for APPROVED sources)."""
    from . import store
    url, data = fetch(src)
    t = table(src, data)
    res = store.save_fetch(conn, url=url, publisher=src["publisher"], raw=store.canonical(t["records"]),
                           published_at=t["published_at"], claims=t["claims"], registry_id=src["id"])
    # the source is approved (collect.py checked it): its market series go live
    with conn.transaction():
        live = conn.execute("""UPDATE market_series SET status = 'active', status_note = NULL
                               WHERE registry_id = %s AND status = 'waiting_for_approval' RETURNING key""",
                            (src["id"],)).fetchall()
    if live:
        print(f"    market series now live: {', '.join(k for (k,) in live)}")
    print(f"    {len(t['records'])} periods, {len(t['claims'])} values -> {res['status']}, "
          f"{res['claims_new']} new claims" + (f" ({'; '.join(t['problems'])})" if t["problems"] else ""))
    return (0, 1) if res["status"] == "unchanged" else (1, 0)


# ------------------------------------------------------------------ dry run (works for proposed sources)
def dry_run(conn, sid: int, path: str | None = None, show: int = 6) -> dict:
    """Parse the file and show what WOULD be stored. Never writes. A proposed source may be dry-run:
    with --file nothing is fetched; without it, the file is fetched once (fenced, robots-checked)."""
    from psycopg.rows import dict_row
    with conn.cursor(row_factory=dict_row) as cur:
        src = cur.execute("SELECT * FROM source_registry WHERE id = %s", (sid,)).fetchone()
    if not src or src["config"].get("adapter") != "dataset_table":
        raise SystemExit(f"source {sid} is not a dataset_table source")
    if path:
        url, data = f"file:{os.path.basename(path)}", open(path, "rb").read()
    else:
        url, data = fetch(src)
    t = table(src, data)
    print(f"[{sid}] {src['name']}  status={src['status']}  (DRY RUN: nothing is stored)")
    print(f"  file: {url}\n  published: {t['published_at']}\n  periods: {len(t['records'])} "
          f"({t['records'][0]['period']} .. {t['records'][-1]['period']}), values: {len(t['claims'])}")
    for p in t["problems"]:
        print(f"  note: {p}")
    preds = [s["predicate"] for s in src["config"]["columns"].values()]
    print("  " + "period".ljust(9) + "".join(p.replace("wb_", "")[:16].rjust(17) for p in preds))
    for rec in t["records"][-show:]:
        print("  " + rec["period"].ljust(9) + "".join(
            (f"{rec[p]:g}" if rec[p] is not None else "-").rjust(17) for p in preds))
    if src["config"].get("frequency") == "month":        # the monthly flags the Markets agent WOULD raise
        from . import markets
        print("  flags that would be raised for the stored months (Markets agent, judge_month):")
        for p in preds:
            vals = [(c["happened_at"].date(), c["value_num"]) for c in t["claims"] if c["predicate"] == p]
            for i, (month, v) in enumerate(vals[1:], 1):
                for f in markets.judge_month(month, v, None, None, [x for _, x in vals[:i]]):
                    print(f"    {p:24} {month:%Y-%m} {f['flag']:12} [{f['severity']}] {f['reason']}")
    return t


def add_parser(sub) -> None:
    d = sub.add_parser("dataset", help="data-table sources (XLSX/CSV): dry-run a source without storing")
    d.add_argument("dcmd", choices=["dry-run"])
    d.add_argument("source", type=int)
    d.add_argument("--file", help="a local copy of the file (nothing is fetched)")
    d.add_argument("--show", type=int, default=6)
    d.set_defaults(func=main)


def main(a: argparse.Namespace) -> int:
    import psycopg
    sys.stdout.reconfigure(encoding="utf-8")
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as conn:
        t = dry_run(conn, a.source, a.file, a.show)
    print(json.dumps({"would_store": {"source_rows": 1, "claims_at_most": len(t["claims"])}}))
    return 0
