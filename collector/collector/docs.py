"""Generic document collectors. Behaviour comes from the registry row's `config`, not from code.

  rss           an RSS feed; each <item> links to an article page
  page_listing  an HTML list page (optionally several pages); each item links to a detail page
  sitemap       the site's sitemap.xml (or .xml.gz), pages whose URL matches a pattern, newest first

config keys
  rss:          content_selector (default "main"), title_selector (default "h1"), kind,
                link_is_encoded_html (true if <link> holds URL-encoded HTML), date_format (if not RFC 822),
                date_timezone (default Europe/Brussels)
  page_listing: listing_url (with {page}), pages, item_selector, link_selector, title_selector,
                date_selector (an element with a datetime attribute, or its text read with date_format),
                content_selector, kind
  known URLs:   collect passes the URLs this source already stored (src["_known_urls"]); rss, page_listing and
                sitemap do not fetch those pages again. They still count toward max_items, so a run looks at the same
                window as before, just without re-downloading it. `collect --full` passes none: everything is re-read.
  both:         follow_pdf: a text the PDF link must contain (e.g. "_en.pdf"). The first matching PDF linked from
                the detail page is fetched (same domain fence, robots.txt and pacing as every page) and its text is
                added to the document; pdf_max_chars (default 60000). Results and financial reports are PDFs.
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
from pypdf import PdfReader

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


def _known(src: dict, url: str) -> bool:
    """Already stored for this source: skip the download (counted in src["_stats"]["known"])."""
    if url in src.get("_known_urls", ()):
        src.setdefault("_stats", {}).setdefault("known", 0)
        src["_stats"]["known"] += 1
        return True
    return False


def _fetch(src: dict, url: str):
    return web.get(url, allowed_domains=src["allowed_domains"], min_interval=src["min_interval_s"])


def _pdf_text(src: dict, url: str) -> str | None:
    """Text of a PDF (fenced, robots-checked, paced like every fetch). None if it fails."""
    import io
    try:
        r = _fetch(src, url)
        if not r.content.startswith(b"%PDF"):
            print(f"    skip pdf {url}: not a PDF")
            return None
        parts = []
        for pg in PdfReader(io.BytesIO(r.content)).pages[:60]:
            try:                      # layout mode keeps words whole ("2026", not "20 26" as plain mode gives)
                parts.append(pg.extract_text(extraction_mode="layout") or "")
            except Exception:
                parts.append(pg.extract_text() or "")
    except Exception as e:  # off-domain, robots, broken file: keep the page text, skip the PDF
        print(f"    skip pdf {url}: {type(e).__name__}: {e}")
        return None
    text = "\n".join(re.sub(r"[ \t]+", " ", p).strip() for p in parts if p.strip())
    return text[: int(src["config"].get("pdf_max_chars", 60000))]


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
    want = cfg.get("follow_pdf")
    if want:                                  # the PDF holds the real text (results, reports)
        links = dict.fromkeys(urljoin(url, a["href"]) for a in page.select('a[href*=".pdf"]'))
        hit = next((p for p in links if want in p), None)
        got = _pdf_text(src, hit) if hit else None
        if got:
            text += f"\n\nFULL TEXT (PDF {hit}):\n{got}"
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
        if _known(src, url):
            stored += 1
            continue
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
            if _known(src, url):
                count += 1
                continue
            got = _detail(src, url)
            if not got:
                continue
            count += 1
            detail_title, text = got
            raw_date = (d.get("datetime") or d.get_text(" ", strip=True)) if d else ""
            yield Doc(url, (t.get_text(" ", strip=True) if t else detail_title) or url, src["publisher"],
                      _parse_date(raw_date, cfg), cfg.get("kind", "document"), text)


SITEMAP_NS = "{http://www.sitemaps.org/schemas/sitemap/0.9}"
URL_DATE = re.compile(r"(20\d{2})-(\d{2})-(\d{2})")


def _sitemap_root(src: dict, url: str):
    import gzip
    body = _fetch(src, url).content
    if body[:2] == b"\x1f\x8b":                                   # sitemap.xml.gz
        body = gzip.decompress(body)
    return ET.fromstring(body)


def _url_date(url: str, cfg: dict) -> str:
    """YYYY-MM-DD from the URL: config.url_date {regex, format} (e.g. Fluxys '/260928_' with '%y%m%d'), else ISO."""
    rule = cfg.get("url_date")
    if rule:
        m = re.search(rule["regex"], url)
        if m:
            try:
                return dt.datetime.strptime(m.group(1), rule["format"]).date().isoformat()
            except ValueError:
                return ""
        return ""
    m = URL_DATE.search(url)
    return "-".join(m.groups()) if m else ""


def _page_date(page: BeautifulSoup) -> str:
    """Publication date the article page states about itself (Open Graph / schema.org / <time>), or ''."""
    for sel, attr in (('meta[property="article:published_time"]', "content"), ('meta[name="date"]', "content"),
                      ('meta[itemprop="datePublished"]', "content"), ("time[datetime]", "datetime")):
        el = page.select_one(sel)
        if el and el.get(attr):
            return el[attr]
    return ""


def sitemap(src: dict):
    """Pages listed in the site's sitemap whose URL matches config.url_pattern, newest first.

    For sites whose news list is built in the browser (no RSS, no server-side list). Same domain fence,
    robots.txt and pacing as every fetch. Order and date: a YYYY-MM-DD in the URL if there is one, else the
    sitemap's <lastmod>; the stored published_at prefers the date the article page states (meta tags), because
    <lastmod> moves when an old page is edited. config: sitemap_urls (list; index files are followed),
    url_pattern (regex), index_pattern (regex: which sub-sitemaps of an index to read), kind, content_selector,
    title_selector, max_age_days (default 365), url_date ({regex, format} when the URL holds a non-ISO date),
    date_from_lastmod (true only where <lastmod> is known to be the publication date).
    """
    cfg = src["config"]
    rx = re.compile(cfg["url_pattern"], re.I)
    queue = list(cfg.get("sitemap_urls") or [src["start_url"]])
    seen, found = set(), {}
    while queue and len(seen) < int(cfg.get("max_sitemaps", 20)):
        u = queue.pop(0)
        if u in seen:
            continue
        seen.add(u)
        try:
            root = _sitemap_root(src, u)
        except Exception as e:                                      # off-domain, robots, not XML: skip that file
            print(f"    skip sitemap {u}: {type(e).__name__}: {e}")
            continue
        if root.tag.endswith("sitemapindex"):
            subs = [s.findtext(f"{SITEMAP_NS}loc") or "" for s in root.iter(f"{SITEMAP_NS}sitemap")]
            want = cfg.get("index_pattern")
            queue += [s.strip() for s in subs if s and (not want or re.search(want, s, re.I))]
            continue
        for e in root.iter(f"{SITEMAP_NS}url"):
            loc = (e.findtext(f"{SITEMAP_NS}loc") or "").strip()
            if loc and rx.search(loc):
                found[loc] = _url_date(loc, cfg) or (e.findtext(f"{SITEMAP_NS}lastmod") or "")[:10]
    oldest = (dt.date.today() - dt.timedelta(days=int(cfg.get("max_age_days", 365)))).isoformat()
    ranked = sorted((d, u) for u, d in found.items() if d and d >= oldest)[::-1]
    stored = 0
    for hint, url in ranked:
        if stored >= src["max_items"]:
            break
        if _known(src, url):
            stored += 1
            continue
        try:
            page = BeautifulSoup(_fetch(src, url).text, "html.parser")
        except Exception as e:
            print(f"    skip {url}: {e}")
            continue
        h = page.select_one(cfg.get("title_selector", "h1"))
        body = page.select_one(cfg.get("content_selector", "main")) or page.body
        if body is None:
            continue
        stated = _parse_date(_page_date(page), cfg)
        if stated is None and (_url_date(url, cfg) or cfg.get("date_from_lastmod")):
            stated = _parse_date(hint, cfg)                          # the URL's own date, or <lastmod> if trusted
        if stated is not None and stated.tzinfo is None:            # "2026-12-03": a local calendar date
            stated = stated.replace(tzinfo=ZoneInfo(cfg.get("date_timezone", "Europe/Brussels")))
        title = h.get_text(" ", strip=True) if h else ""
        if not title:                                                # no <h1>: the page's own og:title / <title>
            og = page.select_one('meta[property="og:title"]')
            title = (og.get("content") if og else "") or (page.title.get_text(strip=True) if page.title else "")
        stored += 1
        yield Doc(url, title or url, src["publisher"],
                  stated, cfg.get("kind", "news"), _clean(body))


def document_list(src: dict):
    """A fixed list of documents (registry type 'custom', adapter 'document_list'): legal texts and rulebooks that are
    one stable URL each, such as EU regulations from the Publications Office's CELLAR open-data API.

    config: documents [{url, title, published_at (YYYY-MM-DD), kind?, accept?, language?}], kind (default
    "regulation"), max_chars (default 400000). accept / language become the Accept / Accept-Language headers (CELLAR
    returns the XHTML text for "application/xhtml+xml" and "eng"). Same domain fence, robots.txt and pacing as every
    fetch; one that fails is skipped. The stored URL is the one in the config (stable), not the redirect target.
    """
    cfg = src["config"]
    for item in cfg.get("documents", []):
        headers = {k: v for k, v in (("Accept", item.get("accept")), ("Accept-Language", item.get("language"))) if v}
        try:
            r = web.get(item["url"], allowed_domains=src["allowed_domains"], min_interval=src["min_interval_s"],
                        headers=headers, timeout=120)
        except Exception as e:
            print(f"    skip {item['url']}: {type(e).__name__}: {e}")
            continue
        if r.content.startswith(b"%PDF"):
            text = _pdf_text(src, item["url"]) or ""
        else:
            page = BeautifulSoup(r.text, "html.parser")
            text = _clean(page.body or page)
        if not text.strip():
            print(f"    skip {item['url']}: no text")
            continue
        published = dt.datetime.fromisoformat(item["published_at"]).replace(tzinfo=dt.timezone.utc) \
            if item.get("published_at") else None
        yield Doc(item["url"], item["title"], src["publisher"], published,
                  item.get("kind", cfg.get("kind", "regulation")), text[: int(cfg.get("max_chars", 400000))])


TYPES = {"rss": rss, "page_listing": page_listing, "sitemap": sitemap}
