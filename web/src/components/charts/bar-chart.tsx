"use client";

import { useEffect, useRef, useState } from "react";
import { fmtNumber, niceTicks } from "@/lib/domain/overview";

export interface Bar {
  label: string;
  value: number;
  /** optional whisker (e.g. the day's min and max) */
  lo?: number;
  hi?: number;
  /** tooltip lines under the value */
  detail?: string;
}

const M = { l: 52, r: 10, t: 10, b: 24 };

/** One series as bars on one axis (daily averages with a min-max whisker, or a distribution's counts). */
export function BarChart({ bars, unit, color = "var(--viz-1)", height = 200 }: { bars: Bar[]; unit: string; color?: string; height?: number }) {
  const ref = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(0);
  const [hover, setHover] = useState<number | null>(null);
  useEffect(() => {
    if (!ref.current) return;
    const ro = new ResizeObserver(([e]) => setWidth(Math.round(e.contentRect.width)));
    ro.observe(ref.current);
    return () => ro.disconnect();
  }, []);

  const vals = bars.flatMap((b) => [b.value, b.lo ?? b.value, b.hi ?? b.value]);
  const ticks = niceTicks(Math.min(0, ...vals), Math.max(0, ...vals), 4);
  const y0 = ticks[0];
  const y1 = ticks[ticks.length - 1];
  const iw = Math.max(0, width - M.l - M.r);
  const ih = height - M.t - M.b;
  const slot = bars.length ? iw / bars.length : 0;
  const bw = Math.max(2, Math.min(36, slot - 2)); // 2px surface gap between neighbouring bars
  const Y = (v: number) => M.t + (1 - (v - y0) / (y1 - y0 || 1)) * ih;
  const every = Math.max(1, Math.ceil(bars.length / Math.max(1, Math.floor(iw / 56))));
  const h = hover != null ? bars[hover] : null;

  return (
    <div ref={ref} className="relative" style={{ height }}>
      {width > 0 && (
        <svg width={width} height={height} role="img" aria-label={`bar chart (${unit})`} onMouseLeave={() => setHover(null)}>
          {ticks.map((v) => (
            <g key={v}>
              <line x1={M.l} x2={width - M.r} y1={Y(v)} y2={Y(v)} className={v === 0 ? "stroke-foreground/40" : "stroke-border"} />
              <text x={M.l - 6} y={Y(v)} dy="0.32em" textAnchor="end" className="fill-muted-foreground text-[10px] tabular-nums">
                {fmtNumber(v, 0)}
              </text>
            </g>
          ))}
          {bars.map((b, i) => {
            const cx = M.l + slot * i + slot / 2;
            const top = Y(Math.max(0, b.value));
            const bottom = Y(Math.min(0, b.value));
            return (
              <g key={i} onMouseEnter={() => setHover(i)}>
                <rect x={M.l + slot * i} y={M.t} width={slot} height={ih} fill="transparent" />
                <rect x={cx - bw / 2} y={top} width={bw} height={Math.max(1, bottom - top)} rx={Math.min(4, bw / 2)} fill={color} opacity={hover == null || hover === i ? 1 : 0.55} />
                {b.lo != null && b.hi != null && (
                  <line x1={cx} x2={cx} y1={Y(b.hi)} y2={Y(b.lo)} className="stroke-foreground/50" strokeWidth={1} />
                )}
                {i % every === 0 && (
                  <text x={cx} y={height - 6} textAnchor="middle" className="fill-muted-foreground text-[10px] tabular-nums">
                    {b.label}
                  </text>
                )}
              </g>
            );
          })}
        </svg>
      )}
      {h && hover != null && (
        <div
          className="pointer-events-none absolute top-1 z-10 rounded-md border bg-popover px-2.5 py-1.5 text-xs shadow-md"
          style={hover > bars.length / 2 ? { right: width - (M.l + slot * hover) + 6 } : { left: M.l + slot * (hover + 1) + 6 }}
        >
          <p className="font-medium">{h.label}</p>
          <p className="tabular-nums">
            {fmtNumber(h.value, 1)} {unit}
          </p>
          {h.lo != null && h.hi != null && (
            <p className="text-muted-foreground tabular-nums">
              min {fmtNumber(h.lo, 1)} · max {fmtNumber(h.hi, 1)}
            </p>
          )}
          {h.detail && <p className="text-muted-foreground">{h.detail}</p>}
        </div>
      )}
    </div>
  );
}
