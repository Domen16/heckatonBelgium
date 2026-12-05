"""Generic document collectors. Behaviour comes from the registry row's `config`, not from code.

  rss           an RSS feed; each <item> links to an article page
  page_listing  an HTML list page (optionally several pages); each item links to a detail page

config keys
  rss:          content_selector (default "main"), title_selector (default "h1"), kind,
                link_is_encoded_html (true if <link> holds URL-encoded HTML), date_format (if not RFC 822),
                date_timezone (default Europe/Brussels)
  page_listing: listing_url (with {page}), pages, item_selector, link_selector, title_selector,
                date_selector (an element with a datetime attribute), content_selector, kind
"""
from __future__ import annotations

import datetime as dt
import email.utils
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from urllib.parse import unquote, urljoin
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup

from . import web


@dataclass
class Doc:
    url: str
    title: str
    publisher: str
    published_at: dt.datetime | None
    kind: str
    text: str


def _clean(node) -> str:
    for bad in node.select("script, style, nav, form, button, .visually-hidden"):
        bad.decompose()
    lines = [re.sub(r"\s+", " ", ln).strip() for ln in node.get_text("\n").splitlines()]
    return "\n".join(ln for ln in lines if ln)


def _fetch(src: dict, url: str):
    return web.get(url, allowed_domains=src["allowed_domains"], min_interval=src["min_interval_s"])


def _detail(src: dict, url: str):
    """Fetch an article page -> (title or None, text, pdf links). None if it fails."""
    cfg = src["config"]
    try:
        page = BeautifulSoup(_fetch(src, url).text, "html.parser")
    except Exception as e:  # off-domain link, robots, 404: skip this item, keep going
        print(f"    skip {url}: {e}")
        return None
    h = page.select_one(cfg.get("title_selector", "h1"))
    body = page.select_one(cfg.get("content_selector", "main")) or page.body
    pdfs = [urljoin(url, a["href"]) for a in body.select('a[href$=".pdf"]')]
    text = _clean(body)
    if pdfs:
        text += "\nFull document (PDF): " + " ".join(dict.fromkeys(pdfs))
    return (h.get_text(" ", strip=True) if h else None), text


def _parse_date(raw: str, cfg: dict) -> dt.datetime | None:
    raw = (raw or "").strip()
    if not raw:
        return None
    try:
        return email.utils.parsedate_to_datetime(raw)            # standard RSS (RFC 822)
    except (TypeError, ValueError):
        pass
    try:
        return dt.datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        pass
    if cfg.get("date_format"):
        try:
            tz = ZoneInfo(cfg.get("date_timezone", "Europe/Brussels"))
            return dt.datetime.strptime(raw, cfg["date_format"]).replace(tzinfo=tz)
        except ValueError:
            pass
    return None


def rss(src: dict):
    cfg = src["config"]
    root = ET.fromstring(_fetch(src, src["start_url"]).content)
    stored = 0                                                    # count kept items, not skipped ones
    for item in root.iter("item"):
        if stored >= src["max_items"]:
            break
        link = item.findtext("link") or ""
        if cfg.get("link_is_encoded_html"):                       # ACER: '%3Ca%20href%3D%22/news/..'
            m = re.search(r'href="([^"]+)"', unquote(link))
            link = m.group(1) if m else ""
        if not link:
            continue
        url = urljoin(src["start_url"], link.strip())
        got = _detail(src, url)
        if not got:
            continue
        title, text = got
        stored += 1
        yield Doc(url, title or (item.findtext("title") or url).strip(), src["publisher"],
                  _parse_date(item.findtext("pubDate"), cfg), cfg.get("kind", "news"), text)


def page_listing(src: dict):
    cfg = src["config"]
    count = 0
    for page in range(int(cfg.get("pages", 1))):
        listing_url = cfg.get("listing_url", src["start_url"]).replace("{page}", str(page))
        listing = BeautifulSoup(_fetch(src, listing_url).text, "html.parser")
        for item in listing.select(cfg["item_selector"]):
            if count >= src["max_items"]:
                return
            a = item.select_one(cfg.get("link_selector", "a"))
            if not a or not a.get("href"):
                continue
            url = urljoin(listing_url, a["href"])
            t = item.select_one(cfg["title_selector"]) if cfg.get("title_selector") else None
            d = item.select_one(cfg["date_selector"]) if cfg.get("date_selector") else None
            got = _detail(src, url)
            if not got:
                continue
            count += 1
            detail_title, text = got
            yield Doc(url, (t.get_text(" ", strip=True) if t else detail_title) or url, src["publisher"],
                      _parse_date(d.get("datetime") if d else "", cfg), cfg.get("kind", "document"), text)


TYPES = {"rss": rss, "page_listing": page_listing}
