"""/reports and /recommendations: the Reporting & Recommendation agent (migration 48). No model call, $0.

  GET  /reports                         editions, newest first (title, period, counts)
  GET  /reports/latest                  the newest edition in full (?period=week|month)
  GET  /reports/{rid}                   one edition in full: at a glance, top developments, coming up, risks and
                                        opportunities, recommendations, by area, blind spots, labels, caveats
  GET  /reports/{rid}/markdown          the same edition as Markdown (export, paste into Teams / e-mail)
  GET  /recommendations                 the register (?status=open|accepted|in_progress|done|dismissed,
                                        ?supported=true|false), each with its current status and history count
  GET  /recommendations/{rec_id}        one recommendation with its full status history
  POST /recommendations/{rec_id}/status {status, note}: record what was done with it (append-only, who and when)

Editions are built by the agent (`python -m agent report build`, daily pipeline step 7), never by the API: an edition
is frozen once stored.
"""
from __future__ import annotations

import re
from typing import Literal

from fastapi import Depends, HTTPException
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field

from .main import app, db, require

CITE = re.compile(r"\s*\[card:[^\]]+\]")
REC_COLS = ("id, department, action, item_title, item_kind, card_ids, created_at, status, status_by, status_at, "
            "status_note, supported, editions")


def _rec(r: dict) -> dict:
    return {**r, "action": CITE.sub("", r["action"]).strip()}


@app.get("/reports", tags=["reporting"], summary="Report editions, newest first")
def reports_list(period: Literal["week", "month"] | None = None, limit: int = 20,
                 user=Depends(require("read")), conn=Depends(db)):
    rows = conn.execute("""SELECT id, edition, period, period_start, period_end, created_at, title,
                                  content->'at_a_glance' AS at_a_glance, stats->'cards' AS cards, stats->'new' AS new
                           FROM reports WHERE (%(p)s::text IS NULL OR period = %(p)s)
                           ORDER BY id DESC LIMIT %(n)s""", {"p": period, "n": min(limit, 100)}).fetchall()
    return {"reports": rows,
            "note": None if rows else "No edition yet: python -m agent report build (daily pipeline step 7)"}


def _one(conn, rid: int | None, period: str | None = None) -> dict:
    r = conn.execute("""SELECT id, edition, period, period_start, period_end, created_at, created_by, title, content,
                               stats, strategy_run FROM reports
                        WHERE (%(i)s::bigint IS NULL OR id = %(i)s) AND (%(p)s::text IS NULL OR period = %(p)s)
                        ORDER BY id DESC LIMIT 1""", {"i": rid, "p": period}).fetchone()
    if not r:
        raise HTTPException(404, "No such report" if rid else "No edition yet: python -m agent report build")
    # the register's CURRENT status next to each recommendation (the edition keeps the status it had when built)
    ids = [x["id"] for x in r["content"].get("recommendations", []) + r["content"].get("no_longer_supported", [])
           if x.get("id")]
    now = {x["id"]: x for x in conn.execute(
        "SELECT id, status, status_by, status_at, supported FROM recommendation_status WHERE id = ANY(%s)",
        (ids,)).fetchall()} if ids else {}
    for x in r["content"].get("recommendations", []) + r["content"].get("no_longer_supported", []):
        x["current"] = now.get(x.get("id"))
    return r


@app.get("/reports/latest", tags=["reporting"], summary="The newest edition in full")
def report_latest(period: Literal["week", "month"] | None = None, user=Depends(require("read")), conn=Depends(db)):
    return _one(conn, None, period)


@app.get("/reports/{rid}", tags=["reporting"], summary="One edition in full, frozen as it was built")
def report_one(rid: int, user=Depends(require("read")), conn=Depends(db)):
    return _one(conn, rid)


@app.get("/reports/{rid}/markdown", tags=["reporting"], response_class=PlainTextResponse,
         summary="One edition as Markdown, to export or paste")
def report_markdown(rid: int, user=Depends(require("read")), conn=Depends(db)):
    r = conn.execute("SELECT markdown FROM reports WHERE id = %s", (rid,)).fetchone()
    if not r:
        raise HTTPException(404, "No such report")
    return PlainTextResponse(r["markdown"], media_type="text/markdown; charset=utf-8")


@app.get("/recommendations", tags=["reporting"],
         summary="The recommendation register: checked Strategic Impact actions with their current status")
def recommendations_list(status: Literal["open", "accepted", "in_progress", "done", "dismissed"] | None = None,
                         supported: bool | None = None, department: str | None = None,
                         user=Depends(require("read")), conn=Depends(db)):
    rows = conn.execute(f"""SELECT {REC_COLS} FROM recommendation_status
                            WHERE (%(s)s::text IS NULL OR status = %(s)s)
                              AND (%(u)s::boolean IS NULL OR supported = %(u)s)
                              AND (%(d)s::text IS NULL OR department = %(d)s)
                            ORDER BY supported DESC, (status IN ('open','accepted','in_progress')) DESC,
                                     created_at DESC, id""",
                        {"s": status, "u": supported, "d": department}).fetchall()
    counts: dict = {}
    for r in rows:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    return {"count": len(rows), "by_status": counts, "recommendations": [_rec(r) for r in rows],
            "labels": {"action": "Checked model text from the Strategic Impact agent: a prompt for expert review",
                       "department": "A generic TSO function (assumption), not Elia's organisation",
                       "supported": "Whether the latest Strategic Impact run still holds this action"}}


@app.get("/recommendations/{rec_id}", tags=["reporting"], summary="One recommendation with its status history")
def recommendation_one(rec_id: int, user=Depends(require("read")), conn=Depends(db)):
    r = conn.execute(f"SELECT {REC_COLS}, narrative_key FROM recommendation_status WHERE id = %s",
                     (rec_id,)).fetchone()
    if not r:
        raise HTTPException(404, "No such recommendation")
    hist = conn.execute("""SELECT at, actor, status, note FROM recommendation_events WHERE recommendation_id = %s
                           ORDER BY at DESC, id DESC""", (rec_id,)).fetchall()
    reps = conn.execute("""SELECT id, title, created_at FROM reports
                           WHERE stats->'rec_keys' ? (SELECT key FROM recommendations WHERE id = %s)
                           ORDER BY id DESC""", (rec_id,)).fetchall()
    return {**_rec(r), "history": hist, "reports": reps}


class RecStatusIn(BaseModel):
    status: Literal["open", "accepted", "in_progress", "done", "dismissed"]
    note: str | None = Field(default=None, max_length=500)


@app.post("/recommendations/{rec_id}/status", tags=["reporting"],
          summary="Record what was done with a recommendation (append-only: who, when, note)")
def recommendation_status(rec_id: int, body: RecStatusIn, user=Depends(require("read")), conn=Depends(db)):
    if not conn.execute("SELECT 1 FROM recommendations WHERE id = %s", (rec_id,)).fetchone():
        raise HTTPException(404, "No such recommendation")
    if body.status == "dismissed" and not (body.note or "").strip():
        raise HTTPException(422, "Say why when dismissing a recommendation (note)")
    conn.execute("""INSERT INTO recommendation_events (recommendation_id, actor, status, note)
                    VALUES (%s,%s,%s,%s)""", (rec_id, user["username"], body.status, (body.note or "").strip() or None))
    return recommendation_one(rec_id, user, conn)
