"""Meetings: a Key Account / Stakeholder Manager's flow from "I meet ENGIE on the 14th" to a saved, checked brief,
notes and follow-ups (migration 56, asked for on 2026-12-10).

  GET    /meetings                      my meetings (upcoming first, then past), with brief and follow-up counts
  POST   /meetings                      plan one: a tracked company, the date, a topic, the grid day to discuss
  GET    /meetings/{id}                 one meeting: its briefs (newest first, the newest in full) and notes
  DELETE /meetings/{id}                 only while it has no brief (briefs are append-only)
  POST   /meetings/{id}/brief           write a meeting brief with Ask (Outlook mode, meeting brief; about $0.015)
                                        and keep it with the meeting; writing it again keeps the older one
  POST   /meetings/{id}/notes           add a note or a follow-up
  PATCH  /meeting-notes/{id}            tick a follow-up off (or on again); the words are never rewritten

Only the owner sees a meeting. The brief is the normal Ask answer (code-written facts with sources, labelled
interpretation, verifier), so nothing here writes facts of its own.
"""
from __future__ import annotations

import datetime as dt
import json
from typing import Literal

from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field

from .main import _llm_conn, app, db, require


class MeetingIn(BaseModel):
    company_id: int = Field(description="a tracked company (GET /companies)")
    meeting_on: dt.date
    topic: str | None = Field(default=None, max_length=200, description="e.g. Monday's price spike, aFRR, tariffs")
    event_day: dt.date | None = Field(default=None, description="the grid day to discuss; default: yesterday")


class NoteIn(BaseModel):
    kind: Literal["note", "follow_up"] = "note"
    text: str = Field(min_length=1, max_length=2000)


class NotePatch(BaseModel):
    done: bool


def _mine(conn, mid: int, user: dict) -> dict:
    m = conn.execute("""SELECT m.*, c.name AS company FROM meetings m JOIN entities c ON c.id = m.company_id
                        WHERE m.id = %s AND m.owner = %s""", (mid, user["username"])).fetchone()
    if not m:
        raise HTTPException(404, "No such meeting of yours")
    return m


@app.get("/meetings", tags=["meetings"], summary="My meetings: upcoming first (soonest first), then past (newest first)")
def meetings_list(user=Depends(require("read")), conn=Depends(db)):
    return conn.execute("""
        SELECT m.id, m.company_id, c.name AS company, m.meeting_on, m.topic, m.event_day, m.created_at,
               m.meeting_on >= current_date AS upcoming,
               (SELECT count(*) FROM meeting_briefs b WHERE b.meeting_id = m.id) AS briefs,
               (SELECT max(b.created_at) FROM meeting_briefs b WHERE b.meeting_id = m.id) AS last_brief_at,
               (SELECT count(*) FROM meeting_notes n WHERE n.meeting_id = m.id AND n.kind = 'follow_up'
                  AND NOT n.done) AS open_follow_ups
        FROM meetings m JOIN entities c ON c.id = m.company_id
        WHERE m.owner = %s
        ORDER BY m.meeting_on < current_date, CASE WHEN m.meeting_on >= current_date THEN m.meeting_on END,
                 m.meeting_on DESC, m.id DESC
        LIMIT 200""", (user["username"],)).fetchall()


@app.post("/meetings", tags=["meetings"], status_code=201, summary="Plan a meeting with a tracked company")
def meeting_add(body: MeetingIn, user=Depends(require("read")), conn=Depends(db)):
    c = conn.execute("SELECT id, name FROM companies WHERE id = %s", (body.company_id,)).fetchone()
    if not c:
        raise HTTPException(422, "Not a tracked company (see GET /companies)")
    if body.event_day and body.event_day > dt.date.today():
        raise HTTPException(422, "The grid day to discuss has to be today or earlier: there is no data for later days")
    r = conn.execute("""INSERT INTO meetings (owner, company_id, meeting_on, topic, event_day)
                        VALUES (%s, %s, %s, %s, %s) RETURNING id""",
                     (user["username"], c["id"], body.meeting_on, (body.topic or "").strip() or None,
                      body.event_day)).fetchone()
    return {"id": r["id"], "company": c["name"]}


@app.get("/meetings/{mid}", tags=["meetings"], summary="One meeting: briefs (the newest in full) and notes")
def meeting_get(mid: int, user=Depends(require("read")), conn=Depends(db)):
    m = _mine(conn, mid, user)
    briefs = conn.execute("""SELECT id, created_at, kind, topic, cost_usd FROM meeting_briefs
                             WHERE meeting_id = %s ORDER BY id DESC""", (mid,)).fetchall()
    latest = None
    if briefs:
        latest = conn.execute("SELECT id, created_at, kind, markdown, result FROM meeting_briefs WHERE id = %s",
                              (briefs[0]["id"],)).fetchone()
    notes = conn.execute("""SELECT id, kind, text, done, done_at, created_by, created_at FROM meeting_notes
                            WHERE meeting_id = %s ORDER BY id""", (mid,)).fetchall()
    return {**m, "briefs": briefs, "latest_brief": latest, "notes": notes}


@app.get("/meetings/{mid}/briefs/{bid}", tags=["meetings"], summary="An older brief of this meeting, in full")
def meeting_brief_get(mid: int, bid: int, user=Depends(require("read")), conn=Depends(db)):
    _mine(conn, mid, user)
    b = conn.execute("""SELECT id, created_at, kind, markdown, result FROM meeting_briefs
                        WHERE id = %s AND meeting_id = %s""", (bid, mid)).fetchone()
    if not b:
        raise HTTPException(404, "No such brief for this meeting")
    return b


@app.delete("/meetings/{mid}", tags=["meetings"], status_code=204, summary="Remove a meeting that has no brief yet")
def meeting_delete(mid: int, user=Depends(require("read")), conn=Depends(db)):
    _mine(conn, mid, user)
    if conn.execute("SELECT 1 FROM meeting_briefs WHERE meeting_id = %s", (mid,)).fetchone():
        raise HTTPException(409, "This meeting has a brief, which is kept: the meeting stays")
    conn.execute("DELETE FROM meetings WHERE id = %s", (mid,))


def brief_question(company: str, meeting_on: dt.date, topic: str | None, event_day: dt.date) -> str:
    """The Ask question for a meeting. The grid day comes first as an ISO date, so the brief is written about it."""
    return (f"What happened on the Belgian grid on {event_day.isoformat()} and what may it mean for {company}? "
            f"I have a meeting with {company} on {meeting_on:%d %B %Y}"
            f"{f' about {topic}' if topic else ''}: how should I prepare?")


@app.post("/meetings/{mid}/brief", tags=["meetings"], status_code=201,
          summary="Write the meeting brief with Ask (LLM about $0.015; facts code-written, the rest checked) and keep it")
def meeting_brief(mid: int, user=Depends(require("ask")), conn=Depends(db)):
    from agent.__main__ import Refused, answer
    m = _mine(conn, mid, user)
    prof = conn.execute("SELECT persona FROM user_profiles WHERE username = %s", (user["username"],)).fetchone()
    day = m["event_day"] or dt.date.today() - dt.timedelta(days=1)
    q = brief_question(m["company"], m["meeting_on"], m["topic"], day)
    with _llm_conn() as lc:
        try:
            r = answer(lc, q, persona=prof["persona"] if prof else None)
        except Refused as e:
            raise HTTPException(429 if e.code == 3 else 400, str(e))
    bid = conn.execute("""
        INSERT INTO meeting_briefs (owner, company_id, topic, markdown, sentences, dropped, cost_usd, kind,
                                    meeting_id, result)
        VALUES (%s, %s, %s, %s, %s, %s, %s, 'outlook', %s, %s) RETURNING id""",
        (user["username"], m["company_id"], m["topic"], r.get("answer_markdown") or r.get("answer") or "",
         json.dumps(r.get("sentences") or [], default=str), json.dumps(r.get("removed") or [], default=str),
         round(float(r.get("cost_usd") or 0), 6), mid, json.dumps(r, default=str))).fetchone()["id"]
    return {"id": bid, "meeting_id": mid, "result": r}


@app.post("/meetings/{mid}/notes", tags=["meetings"], status_code=201, summary="Add a note or a follow-up")
def meeting_note_add(mid: int, body: NoteIn, user=Depends(require("read")), conn=Depends(db)):
    _mine(conn, mid, user)
    return conn.execute("""INSERT INTO meeting_notes (meeting_id, kind, text, created_by) VALUES (%s, %s, %s, %s)
                           RETURNING id, kind, text, done, done_at, created_by, created_at""",
                        (mid, body.kind, body.text.strip(), user["username"])).fetchone()


@app.patch("/meeting-notes/{nid}", tags=["meetings"], summary="Tick a follow-up off, or on again")
def meeting_note_done(nid: int, body: NotePatch, user=Depends(require("read")), conn=Depends(db)):
    n = conn.execute("""SELECT n.id, n.kind FROM meeting_notes n JOIN meetings m ON m.id = n.meeting_id
                        WHERE n.id = %s AND m.owner = %s""", (nid, user["username"])).fetchone()
    if not n:
        raise HTTPException(404, "No such note of yours")
    if n["kind"] != "follow_up":
        raise HTTPException(422, "Only a follow-up can be ticked off")
    return conn.execute("""UPDATE meeting_notes SET done = %s WHERE id = %s
                           RETURNING id, kind, text, done, done_at, created_by, created_at""",
                        (body.done, nid)).fetchone()
