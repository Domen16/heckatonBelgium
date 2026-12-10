"""Collector process: schedules every fetch job, logs each run to collector_runs.

    python -m app.collector
"""
from __future__ import annotations

import logging
import signal
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Callable

from apscheduler.schedulers.background import BackgroundScheduler

from . import anomalies, balancing, config, db, quality
from .ai import agents, classifier, composer, detectors, embed, investigate, links, news_laya, notify
from .sources import elia, energycharts, entsoe, news, regelleistung

log = logging.getLogger("collector")
UTC = timezone.utc
stop = threading.Event()


def job(name: str, fn: Callable[[], tuple[int, list[str]]]) -> Callable[[], None]:
    """Wrap a fetch function: record start/end, rows changed and errors."""
    def run() -> None:
        if stop.is_set():
            return
        run_id = db.run_started(name)
        t0 = time.monotonic()
        try:
            n, errors = fn()
            status = "error" if errors else "ok"
            db.run_finished(run_id, status, n, "; ".join(errors) or None)
            log.info("%s: %s, %d rows changed in %.1fs%s", name, status, n, time.monotonic() - t0,
                     f" ({len(errors)} errors)" if errors else "")
        except Exception as e:
            log.exception("%s crashed", name)
            db.run_finished(run_id, "error", None, f"{type(e).__name__}: {e}")
    run.__name__ = name
    return run


def main() -> None:
    logging.basicConfig(level=config.LOG_LEVEL, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("apscheduler").setLevel(logging.WARNING)
    db.open_pool()
    db.init_schema()
    agents.seed()
    db.mark_interrupted()
    log.info("collector starting; backfill from %s, ENTSO-E %s, classifier %s", config.BACKFILL_START.date(),
             "enabled" if entsoe.enabled() else "disabled (no ENTSOE_TOKEN)",
             config.CLASSIFIER_URL or "off")

    now = datetime.now(UTC)
    soon = lambda s: now + timedelta(seconds=s)  # noqa: E731  stagger the first runs
    sched = BackgroundScheduler(timezone="UTC", job_defaults={"coalesce": True, "max_instances": 1, "misfire_grace_time": 120},
                                executors={"default": {"type": "threadpool", "max_workers": 12}})

    def add(name, fn, *, seconds=None, minutes=None, hours=None, first=0):
        kw = {k: v for k, v in (("seconds", seconds), ("minutes", minutes), ("hours", hours)) if v}
        sched.add_job(job(name, fn), "interval", id=name, next_run_time=soon(first), **kw)

    # Live data
    add("elia.minute", lambda: elia.sync_nrt("minute"), minutes=1, first=1)
    add("elia.nrt", lambda: elia.sync_nrt("nrt"), minutes=3, first=2)
    add("elia.recent", elia.sync_recent, minutes=30, first=5)
    add("prices.energy-charts", energycharts.sync_recent, minutes=30, first=8)
    add("fcr.regelleistung", regelleistung.sync_recent, hours=2, first=12)
    add("news", news.sync, minutes=15, first=15)
    if entsoe.enabled():
        add("prices.entsoe", entsoe.sync_recent, hours=1, first=20)
        add("outages.entsoe", entsoe.sync_outages, minutes=15, first=25)        # REMIT unavailability, BE and neighbours
        add("generation.entsoe", entsoe.sync_generation, minutes=30, first=35)  # neighbours' generation per fuel
        add("reserves.entsoe", entsoe.sync_bids, minutes=15, first=28)          # aFRR / mFRR energy offered in Belgium
    # Balancing calculations (NRV, reserves, mFRR advisory, price estimate, forecast error, typical day) and data quality
    add("balancing.minute", balancing.run_minute, minutes=1, first=40)
    add("balancing.quarter", balancing.run_quarter, minutes=5, first=70)
    add("quality", quality.run, minutes=5, first=85)
    # Anomaly rules: a quick pass over the last days and a full pass over all history
    add("anomalies.recent", lambda: anomalies.run(full=False), minutes=5, first=90)
    add("anomalies.full", lambda: anomalies.run(full=True), hours=1, first=600)
    # AI layer: local classifier labels new news; briefings for new serious/critical events
    if classifier.enabled():
        add("classify.local", classifier.run, minutes=5, first=45)
    add("briefings.auto", composer.auto, minutes=5, first=180)
    # Personalisation: embed new news, recompute which graphs move together (daily), fill personal inboxes
    if embed.available():
        add("embed.news", embed.news_job, minutes=10, first=60)
    add("links.series", links.compute, hours=24, first=240)
    # Change detectors: what changed in each graph over the past days, calibrated on its own history (then routed per profile)
    add("detectors", detectors.run, minutes=15, first=100)
    add("alerts.personal", notify.run, minutes=3, first=120)
    add("investigations", investigate.run_queued, minutes=2, first=150)   # specialist agents on new change alerts and news
    add("laya.news", news_laya.run, minutes=3, first=50)   # Laya classifies new news; checks the data or alerts when it should
    # Backfill (resumable; re-run every 6 h to retry failed chunks)
    if config.ENABLE_BACKFILL:
        add("backfill.elia", lambda: elia.backfill(stop), hours=6, first=30)
        add("backfill.energy-charts", lambda: energycharts.backfill(stop), hours=6, first=60)
        add("backfill.fcr", lambda: regelleistung.backfill(stop), hours=6, first=120)
        if entsoe.enabled():
            add("backfill.entsoe", lambda: entsoe.backfill(stop), hours=6, first=150)
            add("backfill.entsoe.outages", lambda: entsoe.backfill_outages(stop), hours=6, first=60)
            add("backfill.entsoe.generation", lambda: entsoe.backfill_generation(stop), hours=6, first=80)
    add("housekeeping", lambda: (db.prune_runs(14), []), hours=24, first=300)

    sched.start()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    stop.wait()
    log.info("stopping")
    sched.shutdown(wait=False)


if __name__ == "__main__":
    main()
