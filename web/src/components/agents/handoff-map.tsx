"use client";

import { useState } from "react";
import Link from "next/link";
import type { AgentKey, AgentSummary } from "@/lib/api/models";
import { AGENT_INFO, HEALTH_TONE, STAGES } from "@/lib/domain/agents";
import { edgePath, HANDOFFS, MAP, mapLayout } from "@/lib/domain/agent-flow";
import { TONE_BAR } from "@/components/tone-badge";
import { AgentIcon } from "@/components/agents/agent-icon";
import { cn } from "@/lib/utils";

/** The layout is fixed, so it is computed once. */
const LAYOUT = mapLayout();

/**
 * Every agent as a box in its stage column, with an arrow for each hand-off. Point at (or focus) an agent
 * to light up what it gets work from and what it hands on; click it to open the agent's page.
 * `focus` keeps one agent lit (the agent page uses it). Desktop only: phones get the stage list.
 */
export function HandoffMap({ agents, focus }: { agents: AgentSummary[]; focus?: AgentKey }) {
  const { nodes, height } = LAYOUT;
  const [hover, setHover] = useState<AgentKey | null>(null);
  const lit = hover ?? focus ?? null;
  const byKey = new Map(agents.map((a) => [a.key, a]));

  const near = new Set<AgentKey>();
  if (lit) {
    near.add(lit);
    for (const h of HANDOFFS) {
      if (h.from === lit) near.add(h.to);
      if (h.to === lit) near.add(h.from);
    }
  }
  const pct = (v: number, of: number) => `${(v / of) * 100}%`;
  const step = (MAP.width - MAP.colWidth) / (STAGES.length - 1);

  return (
    <div className="relative w-full" style={{ aspectRatio: `${MAP.width} / ${height}` }}>
      <svg viewBox={`0 0 ${MAP.width} ${height}`} className="absolute inset-0 size-full overflow-visible" aria-hidden>
        <defs>
          {(["idle", "lit"] as const).map((k) => (
            <marker key={k} id={`arrow-${k}`} viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
              <path d="M0 0 L8 4 L0 8 z" className={k === "lit" ? "fill-primary" : "fill-muted-foreground/50"} />
            </marker>
          ))}
        </defs>
        {HANDOFFS.map((h) => {
          const a = nodes[h.from], b = nodes[h.to];
          if (!a || !b) return null;
          const on = lit !== null && (h.from === lit || h.to === lit);
          return (
            <path
              key={`${h.from}-${h.to}`}
              d={edgePath(a, b)}
              fill="none"
              markerEnd={`url(#arrow-${on ? "lit" : "idle"})`}
              strokeDasharray={h.kind === "check" ? "4 4" : undefined}
              className={cn(
                "transition-[stroke,opacity] duration-150",
                on ? "stroke-primary" : "stroke-muted-foreground/35",
                lit !== null && !on && "opacity-25",
              )}
              strokeWidth={on ? 2 : 1.25}
            >
              <title>{`${AGENT_INFO[h.from].name} → ${AGENT_INFO[h.to].name}: ${h.what}`}</title>
            </path>
          );
        })}
        {lit &&
          HANDOFFS.filter((h) => h.from === lit || h.to === lit).map((h) => {
            const a = nodes[h.from], b = nodes[h.to];
            if (!a || !b || b.x <= a.x) return null;
            // label forward edges at their middle, so a lit agent says what passes along
            return (
              <text
                key={`l-${h.from}-${h.to}`}
                x={(a.x + MAP.colWidth + b.x) / 2}
                y={(a.y + b.y) / 2 + MAP.nodeH / 2 - 4}
                textAnchor="middle"
                className="fill-primary text-[10px] font-medium [paint-order:stroke] stroke-card stroke-[3px]"
              >
                {h.what}
              </text>
            );
          })}
      </svg>

      {STAGES.map((s, i) => (
        <p
          key={s.key}
          className="absolute top-0 text-xs font-semibold tracking-wide text-muted-foreground uppercase"
          style={{ left: pct(i * step, MAP.width), width: pct(MAP.colWidth, MAP.width) }}
          title={s.hint}
        >
          {s.label}
        </p>
      ))}

      {Object.values(nodes).map((n) => {
        const a = byKey.get(n.key);
        const tone = a ? HEALTH_TONE[a.health.state] : "neutral";
        return (
          <Link
            key={n.key}
            href={`/agents/${n.key}`}
            onMouseEnter={() => setHover(n.key)}
            onMouseLeave={() => setHover(null)}
            onFocus={() => setHover(n.key)}
            onBlur={() => setHover(null)}
            title={AGENT_INFO[n.key].does}
            className={cn(
              "absolute flex items-center gap-1.5 rounded-md border bg-surface px-1.5 text-xs shadow-xs transition-[opacity,box-shadow] duration-150",
              "hover:border-primary focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none",
              lit !== null && !near.has(n.key) && "opacity-40",
              (focus === n.key || hover === n.key) && "border-primary ring-1 ring-primary",
            )}
            style={{ left: pct(n.x, MAP.width), top: pct(n.y, height), width: pct(MAP.colWidth, MAP.width), height: pct(MAP.nodeH, height) }}
          >
            <AgentIcon agent={n.key} className="size-6" />
            <span className="min-w-0 flex-1">
              <span className="block truncate font-medium">{AGENT_INFO[n.key].name}</span>
              <span className="flex items-center gap-1 text-[0.68rem] text-muted-foreground">
                <span className={cn("size-1.5 shrink-0 rounded-full", TONE_BAR[tone])} aria-hidden />
                <span className="truncate">{a ? `${a.actions.toLocaleString("en-GB")} actions` : "no data"}</span>
              </span>
            </span>
          </Link>
        );
      })}
    </div>
  );
}
