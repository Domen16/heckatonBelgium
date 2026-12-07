"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import type { Overview } from "@/lib/api/models";
import { fmtNumber, niceTicks } from "@/lib/domain/overview";

const M = { l: 48, r: 12, t: 30, b: 26 };
const H = 300;
const QH = 15 * 60 * 1000;

function useWidth<T extends HTMLElement>() {
  const ref = useRef<T>(null);
  const [w, setW] = useState(0);
  useEffect(() => {
    if (!ref.current) return;
    const ro = new ResizeObserver(([e]) => setW(Math.round(e.contentRect.width)));
    ro.observe(ref.current);
    return () => ro.disconnect();
  }, []);
  return [ref, w] as const;
}

const utc = (t: number, o: Intl.DateTimeFormatOptions) => new Date(t).toLocaleString("en-GB", { ...o, timeZone: "UTC" });

/** x-axis ticks: every 2 h for a day, every day for a week, every 5 / 15 days beyond. */
function xTicks(start: number, end: number): { t: number; label: string }[] {
  const hours = (end - start) / 3_600_000;
  const step = hours <= 24 ? 2 : hours <= 168 ? 24 : hours <= 720 ? 120 : 360;
  const out = [];
  const first = Math.ceil(start / (step * 3_600_000)) * step * 3_600_000;
  for (let t = first; t <= end; t += step * 3_600_000) {
    out.push({ t, label: step < 24 ? utc(t, { hour: "2-digit", minute: "2-digit" }) : utc(t, { day: "2-digit", month: "short" }) });
  }
  return out;
}

/**
 * Belgian imbalance price, one point per quarter-hour, with the alert periods shaded and the
 * major-alert threshold dashed. Hover for a value; click a shaded period to open its alert.
 */
export function PriceChart({ data, selected, alertHref }: { data: Overview; selected: number | null; alertHref: string }) {
  const router = useRouter();
  const [ref, width] = useWidth<HTMLDivElement>();
  const [hover, setHover] = useState<number | null>(null);

  const pts = useMemo(() => data.series.map((p) => ({ t: Date.parse(p.t), v: p.v })), [data.series]);
  const x0 = Date.parse(data.start);
  const x1 = Date.parse(data.end);
  const vals = pts.map((p) => p.v);
  const ticks = niceTicks(Math.min(0, ...vals), Math.max(data.threshold, ...vals), 8);
  const y0 = ticks[0];
  const y1 = ticks[ticks.length - 1];
  const iw = Math.max(0, width - M.l - M.r);
  const ih = H - M.t - M.b;
  const X = (t: number) => M.l + ((t - x0) / (x1 - x0)) * iw;
  const Y = (v: number) => M.t + (1 - (v - y0) / (y1 - y0)) * ih;

  // break the line where a quarter-hour is missing
  const segments: { t: number; v: number }[][] = [];
  for (const p of pts) {
    const seg = segments.at(-1);
    if (seg && p.t - seg[seg.length - 1].t <= 2 * QH) seg.push(p);
    else segments.push([p]);
  }
  const line = (s: typeof pts) => s.map((p, i) => `${i ? "L" : "M"}${X(p.t).toFixed(1)},${Y(p.v).toFixed(1)}`).join("");
  const area = (s: typeof pts) =>
    `${line(s)}L${X(s[s.length - 1].t).toFixed(1)},${Y(Math.max(y0, 0)).toFixed(1)}L${X(s[0].t).toFixed(1)},${Y(Math.max(y0, 0)).toFixed(1)}Z`;

  // label the highest points of the major alerts (at most two, like the design)
  const peaks = data.bands
    .filter((b) => b.severity === "major" && b.rule === "price_spike")
    .map((b) => {
      const inside = pts.filter((p) => p.t >= Date.parse(b.from) && p.t <= Date.parse(b.to));
      return inside.length ? { band: b, p: inside.reduce((a, c) => (c.v > a.v ? c : a)) } : null;
    })
    .filter((x): x is NonNullable<typeof x> => x !== null)
    .sort((a, b) => b.p.v - a.p.v)
    .slice(0, 2);

  const onMove = (e: React.MouseEvent<SVGSVGElement>) => {
    if (!pts.length) return;
    const r = e.currentTarget.getBoundingClientRect();
    const t = x0 + ((e.clientX - r.left - M.l) / iw) * (x1 - x0);
    let lo = 0;
    let hi = pts.length - 1;
    while (hi - lo > 1) {
      const mid = (lo + hi) >> 1;
      if (pts[mid].t < t) lo = mid;
      else hi = mid;
    }
    setHover(Math.abs(pts[lo].t - t) < Math.abs(pts[hi].t - t) ? lo : hi);
  };
  const h = hover != null ? pts[hover] : null;
  const max = vals.length ? Math.max(...vals) : null;

  return (
    <div ref={ref} className="relative">
      {pts.length === 0 ? (
        <p className="flex h-[300px] items-center justify-center text-sm text-muted-foreground">No Elia imbalance data in this window.</p>
      ) : width > 0 ? (
        <svg
          width={width}
          height={H}
          role="img"
          aria-label={`Imbalance price, ${pts.length} quarter-hours${max != null ? `, highest ${fmtNumber(max)} €/MWh` : ""}; ${data.bands.length} alert period${data.bands.length === 1 ? "" : "s"} shaded`}
          onMouseMove={onMove}
          onMouseLeave={() => setHover(null)}
          className="block select-none"
        >
          <defs>
            <linearGradient id="price-fill" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor="var(--chart-1)" stopOpacity="0.28" />
              <stop offset="100%" stopColor="var(--chart-1)" stopOpacity="0.02" />
            </linearGradient>
          </defs>

          {ticks.map((v) => (
            <g key={v}>
              <line x1={M.l} x2={width - M.r} y1={Y(v)} y2={Y(v)} stroke="var(--border)" strokeWidth={1} />
              <text x={M.l - 8} y={Y(v)} dy="0.32em" textAnchor="end" className="fill-muted-foreground text-[11px] tabular-nums">
                {fmtNumber(v, 0)}
              </text>
            </g>
          ))}
          <text transform={`translate(12 ${M.t + ih / 2}) rotate(-90)`} textAnchor="middle" className="fill-muted-foreground text-[11px]">
            €/MWh
          </text>

          {data.bands.map((b) => {
            const bx = Math.max(M.l, X(Date.parse(b.from)));
            const bw = Math.min(width - M.r, X(Date.parse(b.to) + QH)) - bx;
            if (bw <= 0) return null;
            return (
              <rect
                key={b.id}
                x={bx}
                y={M.t}
                width={bw}
                height={ih}
                fill="var(--chart-1)"
                fillOpacity={b.id === selected ? 0.24 : b.severity === "major" ? 0.14 : 0.07}
                className="cursor-pointer"
                onClick={() => router.push(alertHref.replace("{id}", String(b.id)), { scroll: false })}
              >
                <title>Open this alert</title>
              </rect>
            );
          })}

          <line x1={M.l} x2={width - M.r} y1={Y(data.threshold)} y2={Y(data.threshold)} stroke="var(--muted-foreground)" strokeWidth={1.25} strokeDasharray="6 5" />

          {segments.map((s, i) => (
            <g key={i}>
              {s.length > 1 && <path d={area(s)} fill="url(#price-fill)" />}
              <path d={line(s)} fill="none" stroke="var(--chart-1)" strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />
            </g>
          ))}

          {peaks.map(({ p }) => {
            const label = `${fmtNumber(p.v)} €/MWh`;
            const w = label.length * 6.6 + 14;
            const cx = Math.min(Math.max(X(p.t), M.l + w / 2), width - M.r - w / 2);
            return (
              <g key={p.t} pointerEvents="none">
                <circle cx={X(p.t)} cy={Y(p.v)} r={4.5} fill="var(--chart-1)" stroke="var(--card)" strokeWidth={2} />
                <rect x={cx - w / 2} y={Y(p.v) - 30} width={w} height={20} rx={4} fill="var(--brand-strong)" />
                <text x={cx} y={Y(p.v) - 20} dy="0.34em" textAnchor="middle" className="fill-white text-[11px] font-semibold tabular-nums">
                  {label}
                </text>
              </g>
            );
          })}

          {xTicks(x0, x1).map(({ t, label }) => (
            <text key={t} x={X(t)} y={H - 6} textAnchor="middle" className="fill-muted-foreground text-[11px] tabular-nums">
              {label}
            </text>
          ))}

          {h && (
            <g pointerEvents="none">
              <line x1={X(h.t)} x2={X(h.t)} y1={M.t} y2={M.t + ih} stroke="var(--foreground)" strokeOpacity={0.35} />
              <circle cx={X(h.t)} cy={Y(h.v)} r={4.5} fill="var(--chart-1)" stroke="var(--card)" strokeWidth={2} />
            </g>
          )}
        </svg>
      ) : (
        <div className="h-[300px]" />
      )}

      {h && (
        <div
          className="pointer-events-none absolute z-10 -translate-x-1/2 rounded-md bg-foreground px-2.5 py-1.5 text-xs whitespace-nowrap text-background shadow-md"
          style={{ left: Math.min(Math.max(X(h.t), 70), width - 70), top: Math.max(0, Y(h.v) - 52) }}
          role="status"
        >
          <p className="opacity-80">{utc(h.t, { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" })} UTC</p>
          <p className="font-semibold tabular-nums">{fmtNumber(h.v)} €/MWh</p>
        </div>
      )}
    </div>
  );
}
