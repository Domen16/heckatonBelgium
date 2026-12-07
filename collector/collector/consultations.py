"""Consultations collector: public consultations of CREG and ACER, with their deadline and status. No model, $0.

A registry source of type 'custom' with config {"adapter": "consultations", "site": "creg" | "acer", ...}:
  creg   listing_url "https://www.creg.be/fr/consultations?page={page}", pages N (10 per page, newest first).
         Each item on the listing has title, link, publication date, deadline and status (Ouvert / Fermé).
  acer   listing_url "https://www.acer.europa.eu/documents/public-consultations/calendar" (every consultation),
         min_year Y: only codes like PC_2026_E_10 from year Y on. Status, open and close dates and the policy area
         come from each consultation's own page.

For each consultation:
  - its page is stored as a document (kind 'consultation'), so search, the Topics and Companies agents and Ask
    see it. The text starts with a header (code, status, opening date, deadline, policy area). Unchanged text is
    not embedded again.
  - the `consultations` table holds one row per consultation with its CURRENT status and deadline (a status
    change updates the row; every page version stays in `sources`). The agent reads approved_consultations.
The change detector turns them into alerts: consultation_open (a new open consultation) and consultation_deadline
(an open consultation closing within N days).
"""
from __future__ import annotations

import datetime as dt
import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup

UTC = dt.timezone.utc
STATUS = {"ouvert": "open", "open": "open", "fermé": "closed", "ferme": "closed", "gesloten": "closed",
          "closed": "closed"}


def _soup(src: dict, url: str) -> BeautifulSoup:
    from . import web
    return BeautifulSoup(web.get(url, allowed_domains=src["allowed_domains"],
                                 min_interval=src["min_interval_s"]).text, "html.parser")


def _t(node, sel: str) -> dt.datetime | None:
    el = node.select_one(sel)
    return dt.datetime.fromisoformat(el["datetime"].replace("Z", "+00:00")) if el and el.get("datetime") else None


def _date(s: str | None) -> dt.datetime | None:
    """ACER pages write dates as 05.11.2026."""
    m = re.match(r"(\d{2})\.(\d{2})\.(\d{4})", s or "")
    return dt.datetime(int(m.group(3)), int(m.group(2)), int(m.group(1)), tzinfo=UTC) if m else None


# ------------------------------------------------------------------ listings
def creg_items(src: dict) -> list[dict]:
    cfg, out = src["config"], []
    for page in range(int(cfg.get("pages", 6))):
        soup = _soup(src, cfg["listing_url"].format(page=page))
        for art in soup.select("article.node--consultation"):
            a = art.select_one("a.link-wrapper")
            if not a:
                continue
            url = urljoin(cfg["listing_url"], a["href"])
            st = art.select_one(".field--name-field-status .field__item")
            dom = art.select_one(".field--name-field-domain .field__item, .field--name-field-domain")
            out.append({"url": url, "title": art.select_one(".teaser-title").get_text(" ", strip=True),
                        "code": url.rstrip("/").split("/")[-2] if re.search(r"/\d+$", url) else url.rstrip("/").split("/")[-1],
                        "published_at": _t(art, ".field--name-field-publication-date time"),
                        "deadline": _t(art, ".field--name-field-deadline-date time"),
                        "status": STATUS.get(st.get_text(strip=True).lower(), "unknown") if st else "unknown",
                        "policy_area": dom.get_text(" ", strip=True) if dom else None, "opened_at": None})
    return out


def acer_items(src: dict) -> list[dict]:
    cfg = src["config"]
    soup = _soup(src, cfg["listing_url"])
    links, out = [], []
    for a in soup.select("a[href*='/public-consultation/']"):
        m = re.search(r"/public-consultation/pc[_-]?(\d{4})", a["href"].lower())
        if m and int(m.group(1)) >= int(cfg.get("min_year", 2023)):
            links.append(urljoin(cfg["listing_url"], a["href"]))
    for url in dict.fromkeys(links):
        out.append({"url": url, "title": None, "code": None, "published_at": None, "deadline": None,
                    "status": "unknown", "policy_area": None, "opened_at": None})
    return out


def acer_details(item: dict, text: str, title: str | None) -> dict:
    """Fill status, dates, code and policy area from an ACER consultation page (text joined with ' | ')."""
    def field(label):
        m = re.search(rf"\b{label}\s*\|\s*([^|]+)", text)
        return m.group(1).strip() if m else None
    item["title"] = title or item["title"] or item["url"]
    code = re.match(r"((?:PC|TC)_\d{4}_[A-Z]+_\d+)", item["title"])
    item["code"] = code.group(1) if code else item["url"].rstrip("/").split("/")[-1][:60]
    item["status"] = STATUS.get((field("Status") or "").lower(), "unknown")
    item["opened_at"] = _date(field("Open:"))
    item["deadline"] = _date(field("Close:"))
    if item["deadline"]:                     # ACER closes at the end of the day (Ljubljana time)
        item["deadline"] = item["deadline"].replace(hour=23, minute=59)
    item["published_at"] = item["opened_at"]
    item["policy_area"] = field("Policy area")
    return item


# ------------------------------------------------------------------ store
def header(item: dict) -> str:
    def d(x):
        return f"{x:%d %B %Y}" if x else "not stated"
    return (f"Public consultation {item['code']} by {item['publisher']}. Status: {item['status']}. "
            f"Opened: {d(item['opened_at'] or item['published_at'])}. Deadline: {d(item['deadline'])}."
            + (f" Policy area: {item['policy_area']}." if item.get("policy_area") else ""))


def save(conn, src: dict, item: dict, source_id: int | None) -> None:
    with conn.transaction():
        conn.execute("""
            INSERT INTO consultations (registry_id, publisher, code, title, url, language, status, opened_at, deadline,
                                       published_at, policy_area, source_id)
            VALUES (%(rid)s, %(publisher)s, %(code)s, %(title)s, %(url)s, %(lang)s, %(status)s, %(opened_at)s,
                    %(deadline)s, %(published_at)s, %(policy_area)s, %(source_id)s)
            ON CONFLICT (url) DO UPDATE SET title = EXCLUDED.title, status = EXCLUDED.status,
                opened_at = EXCLUDED.opened_at, deadline = EXCLUDED.deadline, published_at = EXCLUDED.published_at,
                policy_area = EXCLUDED.policy_area,
                source_id = coalesce(EXCLUDED.source_id, consultations.source_id), last_seen = now(),
                updated_at = CASE WHEN (consultations.status, consultations.deadline)
                                       IS DISTINCT FROM (EXCLUDED.status, EXCLUDED.deadline) THEN now()
                                  ELSE consultations.updated_at END""",
            {**item, "rid": src["id"], "lang": src["config"].get("language", "en"), "source_id": source_id})


def collect(conn, src: dict) -> tuple[int, int]:
    """The 'consultations' adapter for collect.py (runs only for APPROVED sources)."""
    from common import embeddings

    from . import chunking, docs, store
    site = src["config"]["site"]
    items = creg_items(src) if site == "creg" else acer_items(src)
    new = unchanged = 0
    for item in items[: src["max_items"]]:
        item["publisher"] = src["publisher"]
        try:
            soup = _soup(src, item["url"])
        except Exception as e:              # off-domain, robots, 404: skip this one, keep going
            print(f"    skip {item['url']}: {e}")
            continue
        main = soup.select_one(src["config"].get("content_selector", "main")) or soup.body
        h1 = soup.select_one("h1")
        if site == "acer":
            acer_details(item, main.get_text(" | ", strip=True), h1.get_text(" ", strip=True) if h1 else None)
        text = header(item) + "\n" + docs._clean(main)
        h = store.sha256(text)
        source_id = None
        if store.known_hash(conn, h):
            unchanged += 1
            source_id = conn.execute("SELECT id FROM sources WHERE content_hash = %s ORDER BY id DESC LIMIT 1",
                                     (h,)).fetchone()[0]
        else:
            doc = docs.Doc(item["url"], item["title"], src["publisher"], item["published_at"], "consultation", text)
            pieces = chunking.chunk(f"{doc.title}\n{doc.text}")
            vectors = [embeddings.to_pgvector(v) for v in embeddings.embed_passages(pieces)]
            source_id = store.save_document(conn, doc, h, pieces, vectors, registry_id=src["id"])["source_id"]
            new += 1
            print(f"    +  {item['code']:22} {item['status']:7} deadline {item['deadline']:%Y-%m-%d}  {item['title'][:60]}"
                  if item["deadline"] else f"    +  {item['code']:22} {item['status']:7} {item['title'][:70]}")
        save(conn, src, item, source_id)
    return new, unchanged
