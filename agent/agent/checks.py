"""Shared code checks: the plain-code tests every agent runs on what a model extracted, BEFORE the verifier.

One place for the rules that were spread over topics.py and technology.py (and borrowed from there by financials,
news and geopolitics). No model, no database, $0, so they are cheap to run on everything and easy to test.

  number_in(value, text)            the number is written in the text (1.5 = "1,5"; 1038.25 = "1.038,25"; 2000 = "2 000")
  tok_in(token, text)               a number token as written ("1,5", "2,000") is also in the text
  numbers(text)                     the number tokens of a text
  unit_in(unit, text)               the unit (MW, %, EUR, ...) is written in the text
  parse_date(s)                     "2026-12-10" / "2026-12" / "2026" -> (date, precision)
  date_in_quote(day, quote, prec)   the date is written in the quote (day: day + month name EN/FR/NL/DE or numeric;
                                    month: month name or MM/YYYY; year: the year)
  norm(text), quote_in(quote, text) the quote is in the text, ignoring case, punctuation and spacing

The verifier (verify.py: does a sentence's MEANING follow from what it cites) is the step after these, and is the
only one that costs money. The old names (technology.number_in, topics.date_in_quote, ...) still work: they point here.
"""
from __future__ import annotations

import datetime as dt
import re

NUM = re.compile(r"-?\d[\d,.]*\d|\d")

MONTHS = {1: "january janvier januari januar jan", 2: "february février fevrier februari februar feb",
          3: "march mars maart märz mar", 4: "april avril apr", 5: "may mai mei",
          6: "june juin juni jun", 7: "july juillet juli jul", 8: "august août aout augustus aug",
          9: "september septembre sept sep", 10: "october octobre oktober oct okt",
          11: "november novembre nov", 12: "december décembre decembre dezember dec dez"}

UNITS = {"mw": ("mw", "megawatt"), "gw": ("gw", "gigawatt"), "kw": ("kw", "kilowatt"), "mwh": ("mwh",),
         "gwh": ("gwh",), "kwh": ("kwh",), "twh": ("twh",), "%": ("%", "percent", "per cent", "prozent", "pour cent"),
         "eur": ("€", "eur", "euro"), "eur million": ("€", "eur", "euro"), "eur billion": ("€", "eur", "euro"),
         "eur/mwh": ("€", "eur", "euro"), "eur/kw": ("€", "eur", "euro"), "eur/kwh": ("€", "eur", "euro"),
         "usd": ("$", "usd", "dollar"), "gbp": ("£", "gbp", "pound"), "gbp million": ("£", "gbp", "pound"), "km": ("km", "kilomet"), "units": ()}


# ---------------------------------------------------------------- numbers and units

def numbers(text: str) -> list[str]:
    return NUM.findall(text or "")


def number_in(value, text: str) -> bool:
    """Is this number written in the text? 1.5 = '1.5' or '1,5'; 1038.25 = '1.038,25'; 2000 = '2,000' or '2 000'."""
    try:
        v = float(value)
    except (TypeError, ValueError):
        return False
    toks = numbers(text) + [m.replace(" ", "").replace(" ", "") for m in
                            re.findall(r"\d{1,3}(?:[  ]\d{3})+", text or "")]
    for t in toks:
        for cand in (t, t.replace(".", "").replace(",", "."), t.replace(",", "")):
            try:
                if abs(float(cand) - v) < 1e-9:
                    return True
            except ValueError:
                pass
    return False


def tok_in(tok: str, text: str) -> bool:
    """A number token as written in a title ('1,5', '1.038,25', '2,000', '2030') is also written in the text."""
    for cand in (tok, tok.replace(".", "").replace(",", "."), tok.replace(",", "")):
        try:
            if number_in(float(cand), text):
                return True
        except ValueError:
            pass
    return False


def unit_in(unit: str | None, text: str) -> bool:
    if not unit or unit.lower() in ("null", "units"):
        return True
    words = UNITS.get(unit.lower().strip())
    if words is None:                    # a unit outside the list counts only when the word itself is in the text
        return unit.lower().strip() in (text or "").lower()
    low = (text or "").lower()
    return not words or any(w in low for w in words)


# ---------------------------------------------------------------- dates

def parse_date(s) -> tuple[dt.date | None, str | None]:
    s = str(s or "").strip()
    try:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
            return dt.date.fromisoformat(s), "day"
        if re.fullmatch(r"\d{4}-\d{2}", s):
            return dt.date(int(s[:4]), int(s[5:7]), 1), "month"
        if re.fullmatch(r"\d{4}", s):
            return dt.date(int(s), 1, 1), "year"
    except ValueError:
        pass
    return None, None


def day_in_quote(day: dt.date, quote: str) -> bool:
    """Is this date written in the quote? Day + month name (any order, EN/FR/NL/DE) or a numeric form."""
    q = quote.lower()
    numeric = [day.isoformat(), f"{day.day:02d}/{day.month:02d}/{day.year}", f"{day.day}/{day.month}/{day.year}",
               f"{day.day:02d}.{day.month:02d}.{day.year}", f"{day.day}.{day.month}.{day.year}",
               f"{day.day:02d}-{day.month:02d}-{day.year}"]
    if any(n in q for n in numeric):
        return True
    for m in MONTHS[day.month].split():
        if re.search(rf"\b{day.day}(?:st|nd|rd|th|er)?\s+{re.escape(m)}\b", q) \
                or re.search(rf"\b{re.escape(m)}\.?\s+{day.day}(?:st|nd|rd|th)?\b", q):
            return True
    return False


def date_in_quote(day: dt.date, quote: str, precision: str = "day") -> bool:
    """The date, at its precision (day / month / year), is written in the quote."""
    if precision == "day":
        return day_in_quote(day, quote)
    if not re.search(rf"(?<!\d){day.year}(?!\d)", quote):
        return False
    if precision == "year":
        return True
    q = quote.lower()
    return (any(re.search(rf"\b{re.escape(m)}\b", q) for m in MONTHS[day.month].split())
            or f"{day.month:02d}/{day.year}" in q or f"{day.month:02d}.{day.year}" in q
            or f"{day.year}-{day.month:02d}" in q)


# ---------------------------------------------------------------- quotes

def norm(t: str) -> str:
    t = (t or "").replace("’", "'").replace("‘", "'").lower()
    return re.sub(r"\s+", " ", re.sub(r"[^\w' ]+", " ", t)).strip()


def quote_in(quote: str, text: str) -> bool:
    """The quote is in the text, ignoring case, punctuation and spacing (an empty quote never is)."""
    q = norm(quote)
    return bool(q) and q in norm(text)
