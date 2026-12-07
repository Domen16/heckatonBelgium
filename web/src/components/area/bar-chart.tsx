"use client";

import { useEffect, useRef, useState } from "react";
import { fmtNumber, niceTicks } from "@/lib/domain/overview";

export interface Bar {
  key: string;
  /** x-axis label (shown for some bars) */
  label: string;
  value: number;
  /** tooltip lines under the value */
  lines?: string[];
}

const M = { l: 52, r: 8, t: 10, b: 24 };

/**
 * One series of bars from a zero baseline: thin bars with rounded tops, a 2px gap, recessive grid.
 * Hover (or focus) a bar for its tooltip. A single series has no legend: the section title names it.
 */
export function BarChart({ bars, unit, color, height = 200, label }: { bars: Bar[]; unit: string; color: string; height?: number; label: string }) {
  const ref = useRef<HTMLDivElement>(null);
  const [w, setW] = useState(0);
  const [hover, setHover] = useState<number | null>(null);
  useEffect(() => {
    if (!ref.current) return;
    const ro = new ResizeObserver(([e]) => setW(Math.round(e.contentRect.width)));
    ro.observe(ref.current);
    return () => ro.disconnect();
  }, []);

  const max = Math.max(1, ...bars.map((b) => b.value));
  const ticks = niceTicks(0, max, 4);
  const top = ticks[ticks.length - 1] || 1;
  // small ranges (dollars per day) need decimals on the axis, or every tick reads 0 or 1
  const dp = top < 10 ? (top <= 2 ? 2 : 1) : 0;
  const iw = Math.max(0, w - M.l - M.r);
  const ih = height - M.t - M.b;
  const step = bars.length ? iw / bars.length : 0;
  const bw = Math.max(2, step - 2);
  const Y = (v: number) => M.t + ih - (v / top) * ih;
  const every = Math.max(1, Math.ceil(bars.length / Math.max(2, Math.floor(iw / 64))));
  const h = hover != null ? bars[hover] : null;

  return (
    <div ref={ref} className="relative" role="img" aria-label={label}>
      {w > 0 && (
        <svg width={w} height={height} className="block text-muted-foreground" onPointerLeave={() => setHover(null)}>
          {ticks.map((t) => (
            <g key={t}>
              <line x1={M.l} x2={w - M.r} y1={Y(t)} y2={Y(t)} stroke="currentColor" strokeOpacity={t === 0 ? 0.35 : 0.12} />
              <text x={M.l - 6} y={Y(t)} dy="0.32em" textAnchor="end" fontSize={11} fill="currentColor">
                {fmtNumber(t, dp)}
              </text>
            </g>
          ))}
          {bars.map((b, i) => {
            const x = M.l + i * step + 1;
            const y = Y(b.value);
            const bh = Math.max(0, M.t + ih - y);
            const r = Math.min(4, bw / 2, bh);
            return (
              <g key={b.key} onPointerEnter={() => setHover(i)}>
                <rect x={M.l + i * step} y={M.t} width={step} height={ih} fill="transparent" />
                {bh > 0 && (
                  <path
                    d={`M${x},${M.t + ih}V${y + r}Q${x},${y} ${x + r},${y}H${x + bw - r}Q${x + bw},${y} ${x + bw},${y + r}V${M.t + ih}Z`}
                    fill={color}
                    fillOpacity={hover == null || hover === i ? 1 : 0.55}
                  />
                )}
                {i % every === 0 && (
                  <text x={x + bw / 2} y={height - 6} textAnchor="middle" fontSize={11} fill="currentColor">
                    {b.label}
                  </text>
                )}
              </g>
            );
          })}
        </svg>
      )}
      {h && (
        <div
          className="pointer-events-none absolute top-0 z-10 w-48 rounded-md border bg-popover px-2.5 py-2 text-xs shadow-md"
          style={{ left: Math.min(Math.max(0, M.l + hover! * step + step + 6), Math.max(0, w - 196)) }}
        >
          <p className="font-semibold">{h.label}</p>
          <p className="tabular-nums">
            {fmtNumber(h.value, Math.max(dp, 2 * Number(top < 10)))} {unit}
          </p>
          {h.lines?.map((l) => (
            <p key={l} className="text-muted-foreground">
              {l}
            </p>
          ))}
        </div>
      )}
    </div>
  );
}
