"use client";

import { useCallback, useEffect, useState, useTransition } from "react";
import { Activity, ExternalLink, Pause, Play, RefreshCw, TriangleAlert } from "lucide-react";
import { Panel } from "@/components/panel";
import { Button } from "@/components/ui/button";
import { TimeChart, type Band, type TimeSeries } from "@/components/charts/time-chart";
import type { LiveCatalogue, LiveData, LivePanel } from "@/lib/api/live-models";
import { fmtNumber } from "@/lib/domain/overview";
import { cn } from "@/lib/utils";
import { liveAction } from "./actions";

const POLL_MS = 30_000;
const MIN = 60_000;
const WINDOWS = [
  { minutes: 60, label: "1 h" },
  { minutes: 180, label: "3 h" },
  { minutes: 720, label: "12 h" },
  { minutes: 1440, label: "24 h" },
  { minutes: 2880, label: "2 days" },
];
/** panels whose series are quarter-hourly (the rest is 1-minute data) */
const QUARTER_HOUR = new Set(["price", "forecast"]);
const brussels = (iso: string) =>
  new Date(iso).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit", timeZone: "Europe/Brussels" });

function PanelChart({ panel, live }: { panel: LivePanel; live: LiveData }) {
  const get = (id: string) => live.series[id];
  const lines: TimeSeries[] = panel.series
    .filter((s) => s.role !== "band" && get(s.id))
    .map((s) => ({ key: s.id, label: s.name, role: s.role === "ref" ? "ref" : "line", t: get(s.id).t.map((x) => x * 1000), v: get(s.id).v }));
  const [lo, hi] = panel.series.filter((s) => s.role === "band").map((s) => get(s.id));
  let band: Band | undefined;
  if (lo && hi) {
    const his = new Map(hi.t.map((t, i) => [t, hi.v[i]]));
    const idx = lo.t.map((t, i) => i).filter((i) => his.has(lo.t[i]));
    band = { label: "Typical range (p10–p90)", t: idx.map((i) => lo.t[i] * 1000), lo: idx.map((i) => lo.v[i]), hi: idx.map((i) => his.get(lo.t[i])!) };
  }
  const bucket = (live.bucket_seconds ?? 60) * 1000;
  const gap = Math.max(3 * bucket, QUARTER_HOUR.has(panel.key) ? 31 * MIN : 3 * MIN);
  const now = Date.parse(live.now);
  const unit = panel.unit === "flag" ? "flag" : panel.unit;

  return (
    <Panel title={panel.title} icon={Activity} hint={panel.note}>
      <dl className="mb-3 flex flex-wrap gap-x-6 gap-y-2">
        {panel.series
          .filter((s) => s.role === "line")
          .map((s) => {
            const l = live.latest[s.id];
            return (
              <div key={s.id} className="min-w-0">
                <dt className="truncate text-xs text-muted-foreground">{s.name}</dt>
                <dd className="text-lg font-semibold tabular-nums">
                  {l ? fmtNumber(l.value, panel.unit === "%" ? 0 : 1) : "–"}
                  <span className="ml-1 text-xs font-normal text-muted-foreground">
                    {unit === "flag" ? "" : unit}
                    {l ? ` · ${brussels(l.ts)}` : ""}
                    {l?.quality === "estimate" ? " · estimate" : ""}
                  </span>
                </dd>
              </div>
            );
          })}
      </dl>
      <TimeChart series={lines} band={band} unit={unit} gapMs={gap} x0={now - live.minutes * MIN} x1={now} height={200} yDomain={unit === "flag" ? [-1, 1] : undefined} decimals={unit === "flag" ? 0 : 1} />
    </Panel>
  );
}

/** Live control-room charts: Grid Intel's 1-minute balancing data and calculations, refreshed every 30 seconds. */
export function LiveBoard({ catalogue, initial, initialPanels }: { catalogue: LiveCatalogue; initial: LiveData | null; initialPanels: string[] }) {
  const [panels, setPanels] = useState(initialPanels);
  const [minutes, setMinutes] = useState(initial?.minutes ?? 180);
  const [live, setLive] = useState<LiveData | null>(initial);
  const [error, setError] = useState<string | null>(null);
  const [paused, setPaused] = useState(false);
  const [pending, start] = useTransition();

  const load = useCallback(
    (p: string[], m: number) =>
      start(async () => {
        const r = await liveAction(p, m);
        if (r.ok) {
          setLive(r.data);
          setError(null);
        } else setError(r.message);
      }),
    [],
  );

  useEffect(() => {
    if (paused) return;
    const id = setInterval(() => {
      if (!document.hidden) load(panels, minutes);
    }, POLL_MS);
    return () => clearInterval(id);
  }, [paused, panels, minutes, load]);

  const toggle = (key: string) => {
    const next = panels.includes(key) ? panels.filter((k) => k !== key) : [...panels, key];
    if (!next.length) return;
    const ordered = catalogue.panels.map((p) => p.key).filter((k) => next.includes(k));
    setPanels(ordered);
    load(ordered, minutes);
  };
  const shown = catalogue.panels.filter((p) => panels.includes(p.key) && live?.series);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <div role="group" aria-label="Panels" className="flex flex-wrap gap-1.5">
          {catalogue.panels.map((p) => (
            <button
              key={p.key}
              type="button"
              aria-pressed={panels.includes(p.key)}
              onClick={() => toggle(p.key)}
              className={cn(
                "rounded-full border px-3 py-1 text-xs transition-colors",
                panels.includes(p.key) ? "border-primary bg-primary/10 text-foreground" : "text-muted-foreground hover:bg-accent",
              )}
            >
              {p.title}
            </button>
          ))}
        </div>
        <div className="ml-auto flex items-center gap-2">
          <select
            aria-label="Time window"
            value={minutes}
            onChange={(e) => {
              const m = Number(e.target.value);
              setMinutes(m);
              load(panels, m);
            }}
            className="h-8 rounded-md border bg-background px-2 text-sm"
          >
            {WINDOWS.map((w) => (
              <option key={w.minutes} value={w.minutes}>
                Last {w.label}
              </option>
            ))}
          </select>
          <Button size="sm" variant="outline" onClick={() => setPaused((x) => !x)} aria-label={paused ? "Resume live updates" : "Pause live updates"}>
            {paused ? <Play className="size-3.5" /> : <Pause className="size-3.5" />} {paused ? "Paused" : "Live"}
          </Button>
          <Button size="sm" variant="outline" onClick={() => load(panels, minutes)} disabled={pending} aria-label="Refresh now">
            <RefreshCw className={cn("size-3.5", pending && "animate-spin")} />
          </Button>
        </div>
      </div>
      <p className="text-xs text-muted-foreground">
        {live ? `Updated ${brussels(live.now)} Brussels time` : "Not loaded"}
        {!paused && " · refreshes every 30 s"} · {catalogue.source}
        {error && <span className="ml-2 text-danger">{error}</span>}
      </p>

      {live && (
        <div className="grid gap-4 xl:grid-cols-2">
          {shown.map((p) => (
            <PanelChart key={p.key} panel={p} live={live} />
          ))}
        </div>
      )}

      {live && (
        <Panel title="Balancing alerts, last 24 h" icon={TriangleAlert} hint="Reserve, mFRR, unusual-for-the-time and data-quality alerts from Grid Intel">
          {live.alerts.length ? (
            <ul className="divide-y text-sm">
              {live.alerts.map((a) => (
                <li key={a.id} className="flex items-start gap-2 py-1.5">
                  <span
                    className={cn(
                      "mt-1.5 inline-block size-2 shrink-0 rounded-full",
                      a.severity === "serious" || a.severity === "critical" ? "bg-danger" : a.severity === "warning" ? "bg-warning" : "bg-muted-foreground",
                    )}
                    aria-hidden
                  />
                  <span className="min-w-0 flex-1">
                    {a.title}
                    <span className="ml-1.5 text-xs text-muted-foreground">
                      {a.severity} · {brussels(a.ts_start)}
                    </span>
                  </span>
                  <a href={a.link} target="_blank" rel="noreferrer" className="shrink-0 text-muted-foreground hover:text-foreground" aria-label="Open in Grid Intel">
                    <ExternalLink className="size-3.5" />
                  </a>
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-sm text-muted-foreground">No balancing alerts in the last 24 hours.</p>
          )}
        </Panel>
      )}
    </div>
  );
}
