"""Delivery channels: one "messenger" shape for every way we reach a person.

  msg = Message(kind="alert", title="Imbalance price spike", severity="major",
                items=[Item("Peak 780.8 EUR/MWh on 3 Dec 14:15 UTC", "✓", [("Elia ods134", "https://...")])])
  send(conn, "ana", "teams", msg, watch_id=1, change_id=42)   -> {"status": "sent", ...}

Watches (alerts), digests and chat answers all call send(). They don't know how Teams or WhatsApp work.

Channels
  feed      nothing to send: the notification row IS the feed item
  log       write what would be sent; send nothing (tests and demos)
  email     REAL when SMTP_HOST is set: plain text + HTML (newsletters) over SMTP. The compose file points it at
            Mailpit (http://localhost:8025), a local inbox where every mail lands and nothing leaves the machine.
            For real mail set SMTP_HOST, SMTP_PORT, SMTP_SECURITY (none / starttls / ssl), SMTP_USER,
            SMTP_PASSWORD and SMTP_FROM in .env. No SMTP_HOST -> stub (written to delivery_log).
  teams     REAL: a Teams "Workflow" webhook (Workflows app: "When a Teams webhook request is received";
            the old Office 365 connector webhooks were retired in May 2026). The message is an Adaptive Card.
            .env: TEAMS_WEBHOOK_URL (default channel) and/or TEAMS_WEBHOOKS="ana=https://...;bram=https://..."
            No URL set -> status "skipped" (and the card is still logged, so you can see it).
  whatsapp  SIMULATED: the exact WhatsApp Cloud API request is built and logged, nothing is sent.
            Alerts we start must be an approved *template* (we use "market_alert"); free text is only
            allowed within 24 h after the person last wrote to us (chat replies).

Secrets: webhook URLs and tokens come from the environment only. They are never logged, stored or
printed; delivery_log names the target ("teams:default", "teams:ana") instead.
"""
from __future__ import annotations

import json
import os
import smtplib
import ssl
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from email.message import EmailMessage
from email.utils import formataddr, make_msgid

from psycopg.types.json import Jsonb

CHANNELS = ("feed", "log", "email", "teams", "whatsapp")
TEAMS_MAX_BYTES = 27_000              # Teams limit is 28 KB per message; keep a margin
WHATSAPP_TEMPLATE = "market_alert"    # must be created and approved in Meta's WhatsApp Manager before going live
APP_URL = os.environ.get("APP_URL", "")      # link to the web app, if there is one


@dataclass
class Item:
    text: str
    mark: str = ""                                  # "✓" verified, "◐" partly, "⚠" not verified, "" none
    links: list[tuple[str, str]] = field(default_factory=list)   # (label, url)


@dataclass
class Message:
    kind: str                                       # alert / digest / answer
    title: str
    items: list[Item]
    severity: str | None = None                     # info / notable / major (alerts)
    facts: list[tuple[str, str]] = field(default_factory=list)   # ("When", "3 Dec 14:15 UTC")
    footer: str = ""


# ------------------------------------------------------------------ rendering
def as_text(msg: Message, short: bool = False) -> str:
    """Plain text: email, log, WhatsApp. short=True: 3 items and 1 link (fits a phone screen)."""
    head = (f"[{msg.severity.upper()}] " if msg.severity else "") + msg.title
    items = msg.items[:3] if short else msg.items
    lines = [head]
    lines += [f"{k}: {v}" for k, v in msg.facts] if not short else []
    for it in items:
        lines.append(f"{it.mark + ' ' if it.mark else ''}{it.text}")
        if not short:
            lines += [f"   {label}: {url}" for label, url in it.links[:2]]
    if short:
        link = next((u for it in msg.items for _, u in it.links), APP_URL)
        if len(msg.items) > 3:
            lines.append(f"(+{len(msg.items) - 3} more in the app)")
        if link:
            lines.append(f"Source: {link}")
    elif msg.footer:
        lines.append(msg.footer)
    return "\n".join(lines)


def teams_card(msg: Message) -> dict:
    """The Teams Workflow webhook body: a message with one Adaptive Card."""
    color = {"major": "Attention", "notable": "Warning"}.get(msg.severity or "", "Default")
    body: list[dict] = [{"type": "TextBlock", "text": msg.title, "weight": "Bolder", "size": "Medium",
                         "wrap": True, "color": color}]
    if msg.severity:
        body.append({"type": "TextBlock", "text": f"{msg.severity.upper()} · {msg.kind}", "isSubtle": True,
                     "spacing": "None", "size": "Small"})
    if msg.facts:
        body.append({"type": "FactSet", "facts": [{"title": k, "value": v} for k, v in msg.facts]})
    for it in msg.items:
        links = " · ".join(f"[{label}]({url})" for label, url in it.links[:2])
        body.append({"type": "TextBlock", "wrap": True, "spacing": "Small",
                     "text": f"{it.mark + ' ' if it.mark else ''}{it.text}" + (f"  \n{links}" if links else "")})
    if msg.footer:
        body.append({"type": "TextBlock", "text": msg.footer, "isSubtle": True, "size": "Small", "wrap": True})
    seen, actions = set(), []
    for it in msg.items:
        for label, url in it.links:
            if url not in seen and len(actions) < 3:
                seen.add(url)
                actions.append({"type": "Action.OpenUrl", "title": f"Source: {label}"[:40], "url": url})
    if APP_URL:
        actions.append({"type": "Action.OpenUrl", "title": "Open Market Radar", "url": APP_URL})
    card = {"type": "AdaptiveCard", "$schema": "http://adaptivecards.io/schemas/adaptive-card.json",
            "version": "1.4", "body": body, "actions": actions}
    payload = {"type": "message", "attachments": [
        {"contentType": "application/vnd.microsoft.card.adaptive", "contentUrl": None, "content": card}]}
    while len(json.dumps(payload).encode()) > TEAMS_MAX_BYTES and len(body) > 3:   # too big: drop the last items
        body.pop(-2 if msg.footer else -1)
    return payload


def whatsapp_request(number: str, msg: Message, reply: bool) -> dict:
    """The WhatsApp Cloud API request body. reply=True (answer within 24 h of their message): free text.
    Otherwise (we start the conversation): the approved template, with 3 short parameters."""
    if reply:
        return {"messaging_product": "whatsapp", "to": number, "type": "text",
                "text": {"preview_url": True, "body": as_text(msg, short=True)[:4000]}}
    first = msg.items[0] if msg.items else Item("")
    link = next((u for it in msg.items for _, u in it.links), APP_URL or "-")
    params = [(f"[{msg.severity.upper()}] " if msg.severity else "") + msg.title, f"{first.mark} {first.text}".strip(), link]
    return {"messaging_product": "whatsapp", "to": number, "type": "template",
            "template": {"name": WHATSAPP_TEMPLATE, "language": {"code": "en"},
                         "components": [{"type": "body", "parameters": [
                             {"type": "text", "text": p[:1000]} for p in params]}]}}


# ------------------------------------------------------------------ targets (secrets stay in the environment)
def _teams_url(owner: str) -> tuple[str | None, str]:
    """(url, name) for this person's Teams webhook: their own one, else the default channel."""
    for part in os.environ.get("TEAMS_WEBHOOKS", "").split(";"):
        user, _, url = part.partition("=")
        if user.strip().lower() == owner and url.strip():
            return url.strip(), f"teams:{owner}"
    url = os.environ.get("TEAMS_WEBHOOK_URL", "").strip()
    return (url or None), "teams:default"


def _address(conn, owner: str, channel: str) -> str | None:
    row = conn.execute("""SELECT external_id FROM user_channels WHERE username = %s AND channel = %s AND active
                          ORDER BY id DESC LIMIT 1""", (owner, channel)).fetchone()
    return row[0] if row else None


def _post(url: str, payload: dict) -> tuple[bool, str]:
    data = json.dumps(payload).encode()
    for attempt in range(2):
        req = urllib.request.Request(url, data=data, method="POST", headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=15) as r:
                return 200 <= r.status < 300, f"HTTP {r.status}"
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503) and attempt == 0:
                time.sleep(3)
                continue
            return False, f"HTTP {e.code}"
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            if attempt == 0:
                time.sleep(2)
                continue
            # the reason only, never the URL (it contains the webhook's secret signature)
            return False, f"not reachable: {type(e).__name__}"
    return False, "failed"


def send_email(to: str, subject: str, text: str, html: str | None = None) -> tuple[str, str]:
    """(status, detail). SMTP settings come from the environment only; the password is never logged."""
    host = os.environ.get("SMTP_HOST", "").strip()
    if not host:
        return "stub", "email is a stub: no SMTP_HOST in .env"
    security = os.environ.get("SMTP_SECURITY", "none").lower()
    port = int(os.environ.get("SMTP_PORT") or {"ssl": 465, "starttls": 587}.get(security, 25))
    m = EmailMessage()
    m["Subject"] = subject
    m["From"] = os.environ.get("SMTP_FROM") or formataddr(("Market Radar", "radar@market-radar.local"))
    m["To"] = to
    m["Message-ID"] = make_msgid(domain="market-radar.local")
    m.set_content(text)
    if html:
        m.add_alternative(html, subtype="html")
    try:
        if security == "ssl":
            server = smtplib.SMTP_SSL(host, port, timeout=20, context=ssl.create_default_context())
        else:
            server = smtplib.SMTP(host, port, timeout=20)
        with server:
            if security == "starttls":
                server.starttls(context=ssl.create_default_context())
            if os.environ.get("SMTP_USER"):
                server.login(os.environ["SMTP_USER"], os.environ.get("SMTP_PASSWORD", ""))
            server.send_message(m)
        return "sent", f"SMTP {host}:{port}"
    except (smtplib.SMTPException, OSError) as e:
        return "failed", f"SMTP {host}:{port}: {type(e).__name__}: {str(e)[:160]}"


# ------------------------------------------------------------------ send
def send(conn, owner: str, channel: str, msg: Message, *, watch_id: int | None = None,
         change_id: int | None = None, digest_id: int | None = None, reply_to: str | None = None,
         html: str | None = None, email_to: str | None = None, newsletter_issue_id: int | None = None) -> dict:
    """Deliver one message to one person on one channel, and log what happened (never the secret).
    html: an HTML version for email (newsletters). email_to: an address that overrides the user's linked one."""
    if channel not in CHANNELS:
        raise ValueError(f"unknown channel {channel}")
    status, target, detail, payload = "skipped", channel, "", None
    if channel == "feed":
        return {"status": "feed", "target": "feed", "detail": "shown in the app feed"}
    if channel == "log":
        status, detail, payload = "stub", "log channel: nothing sent", {"text": as_text(msg)}
    elif channel == "email":
        addr = email_to or _address(conn, owner, "email")
        target = f"email:{owner}"
        payload = {"subject": msg.title, "to": addr, "text": as_text(msg), "html": bool(html)}
        if not addr:
            status, detail = "skipped", "no email address: link one to this user, or give one in the newsletter"
        else:
            status, detail = send_email(addr, msg.title, as_text(msg), html)
    elif channel == "teams":
        url, target = _teams_url(owner)
        payload = teams_card(msg)
        if not url:
            status, detail = "skipped", "no Teams webhook in .env (TEAMS_WEBHOOK_URL / TEAMS_WEBHOOKS)"
        else:
            ok, detail = _post(url, payload)
            status = "sent" if ok else "failed"
    elif channel == "whatsapp":
        number = reply_to or _address(conn, owner, "whatsapp")
        target = f"whatsapp:{owner}"
        if not number:
            status, detail = "skipped", "no WhatsApp number linked to this user"
        else:
            payload = whatsapp_request(number, msg, reply=reply_to is not None)
            status = "simulated"
            detail = ("free-text reply (inside the 24 h window)" if reply_to else
                      f"template '{WHATSAPP_TEMPLATE}' (business-initiated); not sent: WhatsApp is simulated")
    extra = ", newsletter_issue_id" if newsletter_issue_id else ""          # column from migration 51
    conn.execute(f"""INSERT INTO delivery_log (channel, owner, watch_id, message, status, target, detail, kind,
                                               change_id, digest_id, payload{extra})
                     VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s{', %s' if extra else ''})""",
                 (channel, owner, watch_id, as_text(msg, short=True)[:2000], status, target, detail, msg.kind,
                  change_id, digest_id, Jsonb(payload) if payload is not None else None)
                 + ((newsletter_issue_id,) if extra else ()))
    return {"status": status, "target": target, "detail": detail}
