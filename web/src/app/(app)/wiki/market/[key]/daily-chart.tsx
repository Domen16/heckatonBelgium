"use client";

import { useEffect, useRef, useState } from "react";
import { fmtNumber, niceTicks } from "@/lib/domain/overview";
import { fmtDate } from "@/lib/format";

export interface DayPoint {
  day: string;
  min: number | null;
  max: number | null;
  mean: number | null;
  flags: { flag: string; severity: string; reason: string | null }[];
}

const M = { l: 48, r: 12, t: 12, b: 24 };
const H = 220;

/**
 * One series per day: the mean as a line, the day's min–max as a light band behind it, flagged days as
 * ringed markers. Hover for a crosshair and the day's values. The table under the chart is its table view.
 */
export function DailyChart({ days, unit, label }: { days: DayPoint[]; unit: string | null; label: string }) {
  const ref = useRef<HTMLDivElement>(null);
  const [w, setW] = useState(0);
  const [hover, setHover] = useState<number | null>(null);
  useEffect(() => {
    if (!ref.current) return;
    const ro = new ResizeObserver(([e]) => setW(Math.round(e.contentRect.width)));
    ro.observe(ref.current);
    return () => ro.disconnect();
  }, []);

  const pts = days.filter((d) => d.mean != null).slice().sort((a, b) => a.day.localeCompare(b.day));
  if (pts.length < 2) return null;
  const lo = Math.min(...pts.map((p) => p.min ?? p.mean!));
  const hi = Math.max(...pts.map((p) => p.max ?? p.mean!));
  const ticks = niceTicks(Math.min(0, lo), hi, 5);
  const y0 = ticks[0];
  const y1 = ticks[ticks.length - 1];
  const iw = Math.max(0, w - M.l - M.r);
  const ih = H - M.t - M.b;
  const X = (i: number) => M.l + (pts.length === 1 ? iw / 2 : (i / (pts.length - 1)) * iw);
  const Y = (v: number) => M.t + (1 - (v - y0) / (y1 - y0 || 1)) * ih;
  const line = pts.map((p, i) => `${i ? "L" : "M"}${X(i)},${Y(p.mean!)}`).join("");
  const band =
    pts.map((p, i) => `${i ? "L" : "M"}${X(i)},${Y(p.max ?? p.mean!)}`).join("") +
    pts.slice().reverse().map((p, j) => `L${X(pts.length - 1 - j)},${Y(p.min ?? p.mean!)}`).join("") + "Z";
  const every = Math.max(1, Math.ceil(pts.length / Math.max(2, Math.floor(iw / 70))));
  const h = hover != null ? pts[hover] : null;
  const u = unit ? ` ${unit}` : "";

  function onMove(e: React.PointerEvent<SVGRectElement>) {
    const x = e.clientX - e.currentTarget.getBoundingClientRect().left;
    setHover(Math.max(0, Math.min(pts.length - 1, Math.round((x / iw) * (pts.length - 1)))));
  }

  return (
    <div ref={ref} className="relative" role="img" aria-label={`${label}: daily mean with the day's range, ${pts.length} days. The table below has every value.`}>
      {w > 0 && (
        <svg width={w} height={H} className="block overflow-visible text-muted-foreground">
          {ticks.map((t) => (
            <g key={t}>
              <line x1={M.l} x2={w - M.r} y1={Y(t)} y2={Y(t)} stroke="currentColor" strokeOpacity={t === 0 ? 0.35 : 0.12} />
              <text x={M.l - 6} y={Y(t)} dy="0.32em" textAnchor="end" fontSize={11} fill="currentColor">
                {fmtNumber(t)}
              </text>
            </g>
          ))}
          {pts.map((p, i) =>
            i % every === 0 ? (
              <text key={p.day} x={X(i)} y={H - 6} textAnchor="middle" fontSize={11} fill="currentColor">
                {fmtDate(p.day).slice(0, 6)}
              </text>
            ) : null,
          )}
          <path d={band} fill="var(--chart-1)" fillOpacity={0.14} />
          <path d={line} fill="none" stroke="var(--chart-1)" strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />
          {pts.map((p, i) =>
            p.flags.length ? (
              <circle key={p.day} cx={X(i)} cy={Y(p.mean!)} r={5} fill="var(--warning)" stroke="var(--card)" strokeWidth={2} />
            ) : null,
          )}
          {h && (
            <>
              <line x1={X(hover!)} x2={X(hover!)} y1={M.t} y2={M.t + ih} stroke="currentColor" strokeOpacity={0.4} strokeDasharray="3 3" />
              <circle cx={X(hover!)} cy={Y(h.mean!)} r={4.5} fill="var(--chart-1)" stroke="var(--card)" strokeWidth={2} />
            </>
          )}
          <rect x={M.l} y={M.t} width={iw} height={ih} fill="transparent" onPointerMove={onMove} onPointerLeave={() => setHover(null)} />
        </svg>
      )}
      {h && (
        <div
          className="pointer-events-none absolute top-1 z-10 w-52 rounded-md border bg-popover px-2.5 py-2 text-xs shadow-md"
          style={{ left: Math.min(Math.max(0, X(hover!) + 10), Math.max(0, w - 212)) }}
        >
          <p className="font-semibold">{fmtDate(h.day)}</p>
          <dl className="mt-1 grid grid-cols-[auto_1fr] gap-x-3 tabular-nums">
            <dt className="text-muted-foreground">Mean</dt>
            <dd className="text-right">{fmtNumber(h.mean!)}{u}</dd>
            <dt className="text-muted-foreground">Min</dt>
            <dd className="text-right">{h.min != null ? fmtNumber(h.min) + u : "–"}</dd>
            <dt className="text-muted-foreground">Max</dt>
            <dd className="text-right">{h.max != null ? fmtNumber(h.max) + u : "–"}</dd>
          </dl>
          {h.flags.map((f, i) => (
            <p key={i} className="mt-1 border-t pt-1">
              <span className="font-medium">⚑ {f.flag.replace(/_/g, " ")}</span> ({f.severity}){f.reason ? `: ${f.reason}` : ""}
            </p>
          ))}
        </div>
      )}
    </div>
  );
}
