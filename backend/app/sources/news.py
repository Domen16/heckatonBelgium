"""RSS / Atom news feeds. Only feeds that publish an open feed are used; sites that block
automated clients (elia.be, eliagroup.eu, EPEX SPOT, Euractiv) are deliberately left out."""
from __future__ import annotations

import html
import logging
import re
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urljoin

from defusedxml import ElementTree as ET

from .. import db, http
from . import elia

log = logging.getLogger(__name__)
UTC = timezone.utc

# (source name, feed url, language, scope)
FEEDS = [
    ("ACER", "https://www.acer.europa.eu/rss.xml", "en", "regulator"),
    ("European Commission press corner", "https://ec.europa.eu/commission/presscorner/api/rss?language=en&pagesize=50", "en", "regulator"),
    ("Energy-Storage.news", "https://www.energy-storage.news/feed/", "en", "energy"),
    ("pv magazine", "https://www.pv-magazine.com/feed/", "en", "energy"),
    ("pv magazine Deutschland", "https://www.pv-magazine.de/feed/", "de", "energy"),
    ("pv magazine France", "https://www.pv-magazine.fr/feed/", "fr", "energy"),
    ("Clean Energy Wire", "https://www.cleanenergywire.org/rss.xml", "en", "energy"),
    ("electrive", "https://www.electrive.com/feed/", "en", "energy"),
    ("VRT NWS", "https://www.vrt.be/vrtnws/nl.rss.articles.xml", "nl", "general"),
    ("tagesschau", "https://www.tagesschau.de/xml/rss2/", "de", "general"),
]

_TAG = re.compile(r"<[^>]+>")
_WS = re.compile(r"\s+")


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def _text(el) -> str:
    if el is None:
        return ""
    raw = "".join(el.itertext())
    return _WS.sub(" ", html.unescape(_TAG.sub(" ", raw))).strip()


def _child(item, *names):
    for c in item:
        if _local(c.tag) in names:
            return c
    return None


def _date(value: str) -> datetime | None:
    value = (value or "").strip()
    if not value:
        return None
    try:
        d = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        try:
            d = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    return d if d.tzinfo else d.replace(tzinfo=UTC)


def parse(content: bytes, source: str, language: str, scope: str, base_url: str = "") -> list[dict]:
    root = ET.fromstring(content)
    entries = [el for el in root.iter() if _local(el.tag) in ("item", "entry")]
    out = []
    for it in entries:
        title_el = _child(it, "title")
        title = _text(title_el)
        if not title:
            continue
        link = ""
        link_el = _child(it, "link")
        if link_el is not None:
            link = (link_el.get("href") or link_el.text or "").strip()
        # ACER puts an <a href> inside <title> and a mangled copy of it in <link>/<guid>.
        a = next((e for e in title_el.iter() if _local(e.tag) == "a"), None) if title_el is not None else None
        if a is not None and a.get("href") and (not link or "%3Ca" in link):
            link = urljoin(base_url, a.get("href"))
        guid = _text(_child(it, "guid", "id"))
        if not guid or "%3Ca" in guid:
            guid = link or title
        published = None
        for name in ("pubDate", "published", "updated", "date"):
            published = _date(_text(_child(it, name)))
            if published:
                break
        if published is None:  # e.g. ACER: <time datetime="..."> nested in dc:creator
            stamp = next((e.get("datetime") for e in it.iter() if e.get("datetime")), None)
            published = _date(stamp or "")
        summary = _text(_child(it, "description", "summary", "encoded", "content"))
        out.append({
            "source": source, "guid": guid[:500], "url": link or None, "title": title[:500],
            "summary": summary[:1200] or None, "language": language, "scope": scope, "published_at": published,
        })
    return out


def sync() -> tuple[int, list[str]]:
    total, errors = 0, []
    for source, url, language, scope in FEEDS:
        try:
            r = http.get(url, retries=2)
            total += db.upsert_news(parse(r.content, source, language, scope, url))
        except Exception as e:
            log.warning("feed %s failed: %s", source, e)
            errors.append(f"{source}: {e}")
    try:
        total += db.upsert_news(elia.fetch_news())
    except Exception as e:
        errors.append(f"Elia open-data news: {e}")
    return total, errors
