"use client";

import { TriangleAlert } from "lucide-react";
import { BarChart } from "./bar-chart";
import { TimeChart, VIZ, type TimeSeries } from "./time-chart";
import type { ChartBlock, ChartPoint } from "@/lib/api/live-models";
import { fmtUnit, fmtNumber } from "@/lib/domain/overview";

const MIN = 60_000;
const GAP: Record<string, number> = { quarter_hour: 31 * MIN, hour: 121 * MIN, day: 2 * 1440 * MIN };
const MAX_DAYS_OVERLAID = 3;
const utcTime = (iso: string) =>
  new Date(iso).toLocaleString("en-GB", { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit", timeZone: "UTC" });

/**
 * A chart the Ask agent chose (make_chart): the agent picks what to draw, code fetched approved points only.
 * Series with different units are drawn as separate charts on their own axis, never on a second y-axis.
 */
export function AskChart({ block }: { block: ChartBlock }) {
  const { spec, data, summary } = block;
  const unitOf = (s: string) => summary[s]?.unit ?? "";
  const label = (s: string) => spec.labels[s] ?? s;
  const drawn = spec.series.filter((s) => summary[s]);
  const units = [...new Set(drawn.map(unitOf))];

  let body: React.ReactNode = null;
  if (spec.chart_type === "line") {
    body = units.map((u) => {
      const ss = drawn.filter((s) => unitOf(s) === u);
      const series: TimeSeries[] = ss.map((s) => {
        const pts = data[s] as ChartPoint[];
        return { key: s, label: label(s), t: pts.map((p) => Date.parse(p.t)), v: pts.map((p) => p.value) };
      });
      return (
        <figure key={u} className="space-y-1">
          {units.length > 1 && <figcaption className="text-xs font-medium text-muted-foreground">{fmtUnit(u)}</figcaption>}
          <TimeChart series={series} unit={fmtUnit(u)} gapMs={GAP[spec.aggregation] ?? GAP.quarter_hour} tz="UTC" decimals={1} />
        </figure>
      );
    });
  } else if (spec.chart_type === "daily_bars") {
    body = drawn.map((s, i) => (
      <figure key={s} className="space-y-1">
        {drawn.length > 1 && <figcaption className="text-xs font-medium text-muted-foreground">{label(s)} ({fmtUnit(unitOf(s))})</figcaption>}
        <BarChart
          unit={fmtUnit(unitOf(s))}
          color={VIZ[i]}
          bars={(data[s] as ChartPoint[]).map((d) => ({
            label: new Date(d.t).toLocaleDateString("en-GB", { day: "2-digit", month: "short", timeZone: "UTC" }),
            value: d.value,
            lo: d.min,
            hi: d.max,
            detail: d.n ? `${d.n} quarter-hours, average shown` : undefined,
          }))}
        />
      </figure>
    ));
  } else if (spec.chart_type === "distribution") {
    body = drawn.map((s, i) => (
      <figure key={s} className="space-y-1">
        <figcaption className="text-xs font-medium text-muted-foreground">
          {label(s)}: quarter-hours per range of {fmtUnit(unitOf(s))}
        </figcaption>
        <BarChart
          unit="quarter-hours"
          color={VIZ[i]}
          bars={(data[s] as { from: number; to: number; count: number }[]).map((b) => ({
            label: fmtNumber(b.from, 0),
            value: b.count,
            detail: `${fmtNumber(b.from, 1)} to ${fmtNumber(b.to, 1)} ${fmtUnit(unitOf(s))}`,
          }))}
        />
      </figure>
    ));
  } else if (spec.chart_type === "day_comparison") {
    body = drawn.map((s) => {
      const days = Object.entries(data[s] as Record<string, (ChartPoint & { time_of_day: string })[]>).sort(([a], [b]) => a.localeCompare(b));
      const shown = days.slice(-MAX_DAYS_OVERLAID);
      const series: TimeSeries[] = shown.map(([day, pts]) => ({
        key: day,
        label: new Date(day).toLocaleDateString("en-GB", { weekday: "short", day: "2-digit", month: "short", timeZone: "UTC" }),
        // every day on the same 24-hour axis (1 Jan 1970 UTC carries the time of day)
        t: pts.map((p) => Date.parse(`1970-01-01T${p.time_of_day}:00Z`)),
        v: pts.map((p) => p.value),
      }));
      return (
        <figure key={s} className="space-y-1">
          <figcaption className="text-xs font-medium text-muted-foreground">
            {label(s)} by time of day (UTC){days.length > shown.length ? `, the last ${shown.length} of ${days.length} days` : ""}
          </figcaption>
          <TimeChart series={series} unit={fmtUnit(unitOf(s))} gapMs={GAP.quarter_hour} tz="UTC" x0={0} x1={1440 * MIN} />
        </figure>
      );
    });
  }

  const alerts = block.markers.filter((m) => m.kind === "alert").slice(0, 4);
  return (
    <section className="space-y-3 rounded-lg border bg-card p-3" aria-label={spec.title}>
      <h3 className="text-sm font-semibold">{spec.title}</h3>
      {body}
      {alerts.length > 0 && (
        <ul className="space-y-0.5 text-xs text-muted-foreground">
          {alerts.map((m, i) => (
            <li key={i} className="flex gap-1.5">
              <TriangleAlert className="mt-0.5 size-3 shrink-0 text-warning" aria-hidden />
              <span>
                {utcTime(m.from)} UTC: {m.label}
              </span>
            </li>
          ))}
        </ul>
      )}
      <details className="text-xs">
        <summary className="cursor-pointer text-muted-foreground">Show as a table</summary>
        <table className="mt-2 w-full tabular-nums">
          <thead className="text-left text-muted-foreground">
            <tr>
              <th className="py-1 font-medium">Series</th>
              <th className="font-medium">Lowest</th>
              <th className="font-medium">Highest</th>
              <th className="font-medium">Average</th>
              <th className="font-medium">Points</th>
            </tr>
          </thead>
          <tbody>
            {drawn.map((s) => {
              const v = summary[s];
              return (
                <tr key={s} className="border-t">
                  <td className="py-1">{label(s)}</td>
                  <td>
                    {fmtNumber(v.min, 1)} {fmtUnit(v.unit)} <span className="text-muted-foreground">({utcTime(v.min_at)})</span>
                  </td>
                  <td>
                    {fmtNumber(v.max, 1)} {fmtUnit(v.unit)} <span className="text-muted-foreground">({utcTime(v.max_at)})</span>
                  </td>
                  <td>
                    {fmtNumber(v.avg, 1)} {fmtUnit(v.unit)}
                  </td>
                  <td>{v.points}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
        <p className="mt-1.5 text-muted-foreground">
          Every point is an approved value with its source and dates. Sources:{" "}
          {block.sources.slice(0, 4).map((s, i) => (
            <span key={s.id}>
              {i > 0 && ", "}
              <a href={s.url} target="_blank" rel="noreferrer" className="underline underline-offset-2">
                {s.publisher}
              </a>
            </span>
          ))}
          {block.sources.length > 4 && ` and ${block.sources.length - 4} more`}
        </p>
      </details>
    </section>
  );
}
