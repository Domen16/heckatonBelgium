"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { fmtNumber, niceTicks } from "@/lib/domain/overview";
import { cn } from "@/lib/utils";

/** Categorical series colours in fixed order (validated for colour-blind separation in light and dark, globals.css). */
export const VIZ = ["var(--viz-1)", "var(--viz-2)", "var(--viz-3)"] as const;

export interface TimeSeries {
  key: string;
  label: string;
  /** epoch ms */
  t: number[];
  v: (number | null)[];
  /** "line" (a colour from VIZ, in order) or "ref" (dashed neutral reference, e.g. a projection or median) */
  role?: "line" | "ref";
}

export interface Band {
  label: string;
  t: number[];
  lo: number[];
  hi: number[];
}

const M = { l: 52, r: 14, t: 10, b: 24 };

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

/** index of the point nearest to t in a sorted array (binary search) */
function nearest(ts: number[], t: number): number {
  let lo = 0;
  let hi = ts.length - 1;
  while (hi - lo > 1) {
    const mid = (lo + hi) >> 1;
    if (ts[mid] < t) lo = mid;
    else hi = mid;
  }
  return Math.abs(ts[lo] - t) <= Math.abs(ts[hi] - t) ? lo : hi;
}

const HOUR = 3_600_000;
function xTicks(x0: number, x1: number, tz: string): { t: number; label: string }[] {
  const span = (x1 - x0) / HOUR;
  const step = span <= 3 ? 0.5 : span <= 8 ? 1 : span <= 26 ? 3 : span <= 50 ? 6 : span <= 8 * 24 ? 24 : 5 * 24;
  const fmt: Intl.DateTimeFormatOptions =
    step < 24 ? { hour: "2-digit", minute: "2-digit", timeZone: tz } : { day: "2-digit", month: "short", timeZone: tz };
  const out = [];
  for (let t = Math.ceil(x0 / (step * HOUR)) * step * HOUR; t <= x1; t += step * HOUR) {
    out.push({ t, label: new Date(t).toLocaleString("en-GB", fmt) });
  }
  return out;
}

/**
 * Values over time on ONE y-axis (one unit): up to three coloured lines, dashed reference lines, an optional shaded
 * range (e.g. typical p10-p90) and a zero line. Lines break across gaps. Hover: crosshair with every series' value.
 */
export function TimeChart({
  series,
  band,
  unit,
  height = 220,
  gapMs,
  tz = "Europe/Brussels",
  x0: xStart,
  x1: xEnd,
  decimals = 1,
  yDomain,
  className,
}: {
  series: TimeSeries[];
  band?: Band;
  unit: string;
  height?: number;
  /** a longer step than this between two points breaks the line */
  gapMs: number;
  tz?: string;
  x0?: number;
  x1?: number;
  decimals?: number;
  /** fixed y-range (e.g. [-1, 1] for a flag); values outside it widen it */
  yDomain?: [number, number];
  className?: string;
}) {
  const [ref, width] = useWidth<HTMLDivElement>();
  const [hover, setHover] = useState<number | null>(null);

  const colored = useMemo(() => {
    let i = 0;
    return series.map((s) => ({ ...s, color: s.role === "ref" ? "var(--muted-foreground)" : VIZ[i++ % VIZ.length] }));
  }, [series]);

  const allT = series.flatMap((s) => s.t).concat(band?.t ?? []);
  const x0 = xStart ?? Math.min(...allT);
  const x1 = xEnd ?? Math.max(...allT);
  const vals = series
    .flatMap((s) => s.v)
    .concat(band ? [...band.lo, ...band.hi] : [])
    .filter((v): v is number => v != null && Number.isFinite(v));
  const empty = !vals.length || !(x1 > x0);
  const lo = Math.min(...(empty ? [0] : vals), ...(yDomain ? [yDomain[0]] : []));
  const hi = Math.max(...(empty ? [1] : vals), ...(yDomain ? [yDomain[1]] : []));
  const ticks = niceTicks(lo, hi === lo ? lo + 1 : hi, 4);
  const y0 = ticks[0];
  const y1 = ticks[ticks.length - 1];
  const iw = Math.max(0, width - M.l - M.r);
  const ih = height - M.t - M.b;
  const X = (t: number) => M.l + ((t - x0) / (x1 - x0)) * iw;
  const Y = (v: number) => M.t + (1 - (v - y0) / (y1 - y0 || 1)) * ih;

  const path = (t: number[], v: (number | null)[]) => {
    let d = "";
    let prev: number | null = null;
    for (let i = 0; i < t.length; i++) {
      const y = v[i];
      if (y == null) {
        prev = null;
        continue;
      }
      d += `${prev == null || t[i] - prev > gapMs ? "M" : "L"}${X(t[i]).toFixed(1)},${Y(y).toFixed(1)}`;
      prev = t[i];
    }
    return d;
  };
  const bandPath = band?.t.length
    ? band.t.map((t, i) => `${i ? "L" : "M"}${X(t).toFixed(1)},${Y(band.hi[i]).toFixed(1)}`).join("") +
      band.t
        .map((t, i) => ({ t, v: band.lo[i] }))
        .reverse()
        .map((p) => `L${X(p.t).toFixed(1)},${Y(p.v).toFixed(1)}`)
        .join("") +
      "Z"
    : "";

  const fmtT = (t: number) =>
    new Date(t).toLocaleString("en-GB", { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit", timeZone: tz });
  const u = unit === "flag" ? "" : ` ${unit}`;
  type Row = { label: string; color: string; v: number | null; ref: boolean; range?: readonly [number, number] };
  const hoverRows: Row[] =
    hover == null
      ? []
      : [
          ...colored
            .filter((s) => s.t.length)
            .map((s) => {
              const i = nearest(s.t, hover);
              return { label: s.label, color: s.color, v: Math.abs(s.t[i] - hover) <= gapMs ? s.v[i] : null, ref: s.role === "ref" };
            }),
          ...(band?.t.length
            ? (() => {
                const i = nearest(band.t, hover);
                return Math.abs(band.t[i] - hover) <= gapMs
                  ? [{ label: band.label, color: "var(--muted-foreground)", v: null, range: [band.lo[i], band.hi[i]] as const, ref: true }]
                  : [];
              })()
            : []),
        ];

  return (
    <div className={cn("min-w-0", className)}>
      {colored.length + (band ? 1 : 0) > 1 && (
        <ul className="mb-1.5 flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground">
          {colored.map((s) => (
            <li key={s.key} className="flex items-center gap-1.5">
              <svg width="16" height="8" aria-hidden>
                <line x1="1" x2="15" y1="4" y2="4" stroke={s.color} strokeWidth="2" strokeLinecap="round" strokeDasharray={s.role === "ref" ? "3 3" : undefined} />
              </svg>
              {s.label}
            </li>
          ))}
          {band && (
            <li className="flex items-center gap-1.5">
              <span className="inline-block h-2.5 w-4 rounded-sm bg-muted-foreground/20" aria-hidden />
              {band.label}
            </li>
          )}
        </ul>
      )}
      <div ref={ref} className="relative" style={{ height }}>
        {width > 0 && !empty && (
          <svg
            width={width}
            height={height}
            role="img"
            aria-label={`${series.map((s) => s.label).join(", ")} (${unit})`}
            onMouseMove={(e) => {
              const r = e.currentTarget.getBoundingClientRect();
              const px = e.clientX - r.left;
              setHover(px < M.l || px > width - M.r ? null : x0 + ((px - M.l) / iw) * (x1 - x0));
            }}
            onMouseLeave={() => setHover(null)}
          >
            {ticks.map((v) => (
              <g key={v}>
                <line x1={M.l} x2={width - M.r} y1={Y(v)} y2={Y(v)} className={v === 0 ? "stroke-foreground/40" : "stroke-border"} strokeWidth={1} />
                <text x={M.l - 6} y={Y(v)} dy="0.32em" textAnchor="end" className="fill-muted-foreground text-[10px] tabular-nums">
                  {fmtNumber(v, Math.abs(y1 - y0) < 5 ? 1 : 0)}
                </text>
              </g>
            ))}
            {xTicks(x0, x1, tz).map((tk) => (
              <text key={tk.t} x={X(tk.t)} y={height - 6} textAnchor="middle" className="fill-muted-foreground text-[10px] tabular-nums">
                {tk.label}
              </text>
            ))}
            {bandPath && <path d={bandPath} className="fill-muted-foreground/15" />}
            {colored.map((s) => (
              <path
                key={s.key}
                d={path(s.t, s.v)}
                fill="none"
                stroke={s.color}
                strokeWidth={s.role === "ref" ? 1.5 : 2}
                strokeDasharray={s.role === "ref" ? "4 3" : undefined}
                strokeLinejoin="round"
                strokeLinecap="round"
              />
            ))}
            {hover != null && (
              <g pointerEvents="none">
                <line x1={X(hover)} x2={X(hover)} y1={M.t} y2={M.t + ih} className="stroke-foreground/30" strokeWidth={1} />
                {hoverRows.map(
                  (r) =>
                    r.v != null &&
                    !r.ref && <circle key={r.label} cx={X(hover)} cy={Y(r.v)} r={4} fill={r.color} className="stroke-card" strokeWidth={2} />,
                )}
              </g>
            )}
          </svg>
        )}
        {empty && width > 0 && (
          <p className="grid h-full place-items-center text-sm text-muted-foreground">No values in this window yet.</p>
        )}
        {hover != null && hoverRows.length > 0 && (
          <div
            className="pointer-events-none absolute top-1 z-10 min-w-40 rounded-md border bg-popover px-2.5 py-1.5 text-xs shadow-md"
            style={X(hover) > width / 2 ? { right: width - X(hover) + 10 } : { left: X(hover) + 10 }}
          >
            <p className="mb-1 font-medium">{fmtT(hover)}</p>
            {hoverRows.map((r) => (
              <p key={r.label} className="flex items-center justify-between gap-3">
                <span className="flex items-center gap-1.5 text-muted-foreground">
                  <span className="inline-block size-2 rounded-full" style={{ background: r.color }} aria-hidden /> {r.label}
                </span>
                <span className="tabular-nums">
                  {r.range
                    ? `${fmtNumber(r.range[0], decimals)} – ${fmtNumber(r.range[1], decimals)}${u}`
                    : r.v == null
                      ? "–"
                      : `${fmtNumber(r.v, decimals)}${u}`}
                </span>
              </p>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
