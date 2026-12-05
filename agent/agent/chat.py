"""Chat channels (two-way): a question arrives from Teams or WhatsApp, the SAME verified answer goes back.

  python -m agent chat --channel whatsapp --from +32470000001 "What was the highest imbalance price on 3 Dec?"
  POST /chat/incoming {"channel": "whatsapp", "sender": "+32470000001", "text": "..."}   (API, shared secret)

Rules
  - Who is asking: the sender (WhatsApp number / Teams user id) must be linked to ONE active app user in
    user_channels. Unknown sender -> a fixed reply and NO data, logged as unknown_sender.
  - Same answer path as the app: tools on approved data only, the citation check, the verifier.
    A chat answer is never weaker than the app.
  - Every question and reply is logged in chat_messages (audit + cost).
  - WhatsApp replies are free text (allowed: the person wrote to us within the last 24 h), short:
    each sentence with its check mark and one source link. Teams gets an Adaptive Card, returned to the
    caller (a Teams bot posts it in the conversation; the bot itself is a later step).
"""
from __future__ import annotations

import re

from common import channels

UNKNOWN = ("Hello! This {what} is not linked to a Market Radar account yet, so I can't share any data. "
           "Please ask your Market Radar admin to link it.")
MARKS = {"supported": "✓", "partly": "◐", "not_supported": "⚠"}


def _norm_sender(channel: str, sender: str) -> str:
    s = sender.strip()
    if channel == "whatsapp":                      # "+32 470 00 00 01" / "0032470..." -> "+32470000001"
        s = re.sub(r"[^\d+]", "", s)
        s = "+" + s[2:] if s.startswith("00") else s
    return s


def who(conn, channel: str, sender: str) -> str | None:
    row = conn.execute("""SELECT uc.username FROM user_channels uc JOIN app_users u ON u.username = uc.username
                          WHERE uc.channel = %s AND uc.external_id = %s AND uc.active AND u.active
                          ORDER BY uc.id DESC LIMIT 1""", (channel, _norm_sender(channel, sender))).fetchone()
    return row[0] if row else None


def answer_message(question: str, r: dict) -> channels.Message:
    items = []
    for s in r.get("sentences") or []:
        v = (s.get("verification") or {}).get("verdict")
        links = [(c.get("label") or c.get("publisher") or "source", c["url"])
                 for c in s.get("citations", []) if c.get("url")][:1]
        text = re.sub(r"\s*\[(?:claim|source|doc)\s*:\s*\d+\]", "", s["text"]).strip().lstrip("-•* ")
        items.append(channels.Item(text, MARKS.get(v, ""), links))
    if not items:
        items = [channels.Item(r.get("answer") or "I don't know.")]
    return channels.Message(kind="answer", title=f"Q: {question[:120]}", items=items,
                            footer="✓ = checked against its source by a second model.")


def handle(conn, channel: str, sender: str, text: str) -> dict:
    """One incoming chat message -> reply (text + channel payload), logged. Never raises for the caller."""
    from .__main__ import Refused, answer
    if channel not in ("teams", "whatsapp"):
        raise ValueError("chat channels: teams, whatsapp")
    text = (text or "").strip()[:1000]
    user = who(conn, channel, sender)
    status, run_id, cost = "answered", None, 0.0
    if not user:
        status = "unknown_sender"
        msg = channels.Message(kind="answer", title="Market Radar", items=[channels.Item(
            UNKNOWN.format(what="WhatsApp number" if channel == "whatsapp" else "Teams account"))])
    elif not text:
        status = "refused"
        msg = channels.Message(kind="answer", title="Market Radar",
                               items=[channels.Item("Ask me a question about the Belgian balancing market.")])
    else:
        try:
            r = answer(conn, text)
            run_id, cost = r.get("run_id"), float(r.get("cost_usd") or 0) + float(r.get("verifier_cost_usd") or 0)
            msg = answer_message(text, r)
        except Refused as e:
            status = "refused"
            msg = channels.Message(kind="answer", title="Market Radar", items=[channels.Item(f"Sorry: {e}")])
        except Exception as e:          # a chat user gets a short apology; the log keeps the reason
            status = "error"
            msg = channels.Message(kind="answer", title="Market Radar",
                                   items=[channels.Item("Sorry, something went wrong. Please try again later.")])
            print(f"chat error: {type(e).__name__}: {e}")
    reply_text = channels.as_text(msg, short=(channel == "whatsapp"))
    delivery = None
    if channel == "whatsapp":
        # The reply goes to the number that wrote, even an unknown one (with no data in it).
        delivery = channels.send(conn, user or "(unknown)", "whatsapp", msg, reply_to=_norm_sender(channel, sender)) \
            if user else None
        payload = channels.whatsapp_request(_norm_sender(channel, sender), msg, reply=True)
    else:
        payload = channels.teams_card(msg)
    conn.execute("""INSERT INTO chat_messages (channel, sender, username, question, reply, status, run_id, cost_usd)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""",
                 (channel, _norm_sender(channel, sender), user, text, reply_text, status, run_id, cost))
    return {"status": status, "user": user, "reply_text": reply_text, "payload": payload, "delivery": delivery,
            "cost_usd": cost}


def main(argv: list[str]) -> int:
    import argparse
    import os

    import psycopg
    a = argparse.ArgumentParser(prog="agent chat")
    a.add_argument("--channel", required=True, choices=["teams", "whatsapp"])
    a.add_argument("--from", dest="sender", required=True)
    a.add_argument("text", nargs="+")
    args = a.parse_args(argv)
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as conn:
        r = handle(conn, args.channel, args.sender, " ".join(args.text))
    print(f"[{r['status']}] user={r['user'] or '(unknown)'} cost=${r['cost_usd']:.6f}"
          + (f" delivery={r['delivery']['status']}" if r["delivery"] else ""))
    print(r["reply_text"])
    return 0
