"use client";

import { useMemo, useRef, useState } from "react";
import Link from "next/link";
import { Grid3x3, Table2 } from "lucide-react";
import type { AgentKey, AgentsOverview } from "@/lib/api/models";
import { AGENT_INFO, bucketLabel, fmtMetric, heatLevel } from "@/lib/domain/agents";
import { Panel } from "@/components/panel";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

/** One hue, from the card surface to the brand colour: works in light and dark without a second ramp. */
function fill(level: number): string | undefined {
  if (level <= 0) return undefined;
  return `color-mix(in oklab, var(--primary) ${Math.round(level * 100)}%, var(--card))`;
}

/** A few axis labels: day starts for a week, every 6 h for a day, every 5th day for a month. */
function tickAt(startIso: string, i: number, bucketSeconds: number): string | null {
  const t = new Date(new Date(startIso).getTime() + i * bucketSeconds * 1000);
  const fmt = (o: Intl.DateTimeFormatOptions) => t.toLocaleString("en-GB", { ...o, timeZone: "UTC" });
  if (bucketSeconds >= 86400) return i % 5 === 0 ? fmt({ day: "2-digit", month: "short" }) : null;
  if (bucketSeconds >= 4 * 3600) return t.getUTCHours() === 0 ? fmt({ day: "2-digit", month: "short" }) : null;
  return t.getUTCHours() % 6 === 0 ? fmt({ hour: "2-digit", minute: "2-digit" }) : null;
}

interface Hover {
  agent: AgentKey;
  i: number;
  x: number;
  y: number;
}

/**
 * When each agent acted: one row per agent, one column per time slot, stronger colour = more actions.
 * Hover a cell for the numbers; the table view has the same data for keyboard and screen-reader users.
 */
export function ActivityHeatmap({ heat, order, hrefs }: { heat: AgentsOverview["heat"]; order: AgentKey[]; hrefs: Record<AgentKey, string> }) {
  const [table, setTable] = useState(false);
  const [hover, setHover] = useState<Hover | null>(null);
  const box = useRef<HTMLDivElement>(null);
  const max = useMemo(() => Math.max(1, ...order.flatMap((a) => heat.rows[a].map((c) => c[0]))), [heat, order]);
  const cols = `minmax(7rem, 11rem) repeat(${heat.buckets}, minmax(0, 1fr))`;
  const slot = (i: number) => bucketLabel(heat.start, i, heat.bucket_seconds);
  const unit = heat.bucket_seconds >= 86400 ? "day" : heat.bucket_seconds >= 4 * 3600 ? "4 hours" : "hour";

  const onEnter = (agent: AgentKey, i: number, el: HTMLElement) => {
    const b = box.current?.getBoundingClientRect();
    const r = el.getBoundingClientRect();
    if (b) setHover({ agent, i, x: r.left - b.left + r.width / 2, y: r.top - b.top });
  };

  return (
    <Panel
      title="When the agents acted"
      icon={Grid3x3}
      hint={`One column per ${unit} (UTC). A stronger colour means more actions; hover a cell for details.`}
      actions={
        <Button variant="outline" size="sm" onClick={() => setTable((t) => !t)} aria-pressed={table}>
          {table ? <Grid3x3 aria-hidden /> : <Table2 aria-hidden />} {table ? "Heatmap" : "Table"}
        </Button>
      }
    >
      {table ? (
        <div className="max-h-96 overflow-auto rounded border">
          <table className="w-full text-xs">
            <caption className="sr-only">Actions per agent per {unit}</caption>
            <thead className="sticky top-0 bg-muted">
              <tr>
                <th scope="col" className="px-2 py-1 text-left font-semibold">Time slot (UTC)</th>
                {order.map((a) => (
                  <th key={a} scope="col" className="px-2 py-1 text-right font-semibold whitespace-nowrap">{AGENT_INFO[a].name}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {Array.from({ length: heat.buckets }, (_, i) => i)
                .filter((i) => order.some((a) => heat.rows[a][i][0] > 0))
                .reverse()
                .map((i) => (
                  <tr key={i} className="border-t">
                    <th scope="row" className="px-2 py-1 text-left font-normal whitespace-nowrap">{slot(i)}</th>
                    {order.map((a) => (
                      <td key={a} className="px-2 py-1 text-right tabular-nums">{heat.rows[a][i][0] || ""}</td>
                    ))}
                  </tr>
                ))}
            </tbody>
          </table>
        </div>
      ) : (
        <div ref={box} className="relative overflow-x-auto" onMouseLeave={() => setHover(null)}>
          <div className="grid min-w-[36rem] gap-[2px]" style={{ gridTemplateColumns: cols }} role="img" aria-label="Heatmap of agent actions over time; use the Table button for the numbers">
            {order.map((a) => (
              <div key={a} className="contents">
                <Link href={hrefs[a]} className="truncate pr-2 text-xs leading-5 text-muted-foreground hover:text-foreground hover:underline">
                  {AGENT_INFO[a].name}
                </Link>
                {heat.rows[a].map(([n], i) => (
                  <div
                    key={i}
                    onMouseEnter={(e) => onEnter(a, i, e.currentTarget)}
                    className={cn(
                      "h-5 rounded-[3px]",
                      n === 0 && "bg-muted/60",
                      hover?.agent === a && hover.i === i && "outline-2 outline-offset-1 outline-foreground",
                    )}
                    style={{ background: fill(heatLevel(n, max)) }}
                  />
                ))}
              </div>
            ))}
            <span />
            {Array.from({ length: heat.buckets }, (_, i) => {
              const t = tickAt(heat.start, i, heat.bucket_seconds);
              return (
                <span key={i} className="relative h-4">
                  {t && <span className="absolute left-0 border-l pl-1 text-[0.65rem] whitespace-nowrap text-muted-foreground">{t}</span>}
                </span>
              );
            })}
          </div>

          {hover && (
            <div
              className="pointer-events-none absolute z-10 w-max max-w-64 -translate-x-1/2 -translate-y-full rounded-md bg-foreground px-3 py-2 text-xs text-background shadow-md"
              style={{ left: hover.x, top: hover.y - 6 }}
              role="status"
            >
              <p className="font-semibold">{AGENT_INFO[hover.agent].name}</p>
              <p className="opacity-80">{slot(hover.i)}</p>
              <p className="mt-1 tabular-nums">
                {heat.rows[hover.agent][hover.i][0].toLocaleString("en-GB")} action{heat.rows[hover.agent][hover.i][0] === 1 ? "" : "s"}
                {heat.rows[hover.agent][hover.i][1] > 0 && ` · ${fmtMetric(heat.rows[hover.agent][hover.i][1], "usd")}`}
              </p>
            </div>
          )}

          <div className="mt-3 flex items-center justify-end gap-1.5 text-[0.7rem] text-muted-foreground" aria-hidden>
            <span>0</span>
            <span className="size-3 rounded-[3px] bg-muted/60" />
            {[0.2, 0.45, 0.7, 1].map((l) => (
              <span key={l} className="size-3 rounded-[3px]" style={{ background: fill(l) }} />
            ))}
            <span className="tabular-nums">{max.toLocaleString("en-GB")} actions</span>
          </div>
        </div>
      )}
    </Panel>
  );
}
