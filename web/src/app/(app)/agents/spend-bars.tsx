import Link from "next/link";
import { CircleDollarSign } from "lucide-react";
import type { AgentSummary } from "@/lib/api/models";
import { AGENT_INFO, fmtMetric, fmtTokens } from "@/lib/domain/agents";
import { Panel } from "@/components/panel";

/** AI spend per agent in the window: one series, so one hue and no legend; each bar carries its value as text. */
export function SpendBars({ agents, windowLabel, className }: { agents: AgentSummary[]; windowLabel: string; className?: string }) {
  const paid = agents.filter((a) => AGENT_INFO[a.key].llm).sort((a, b) => b.cost_usd - a.cost_usd);
  const spent = paid.filter((a) => a.cost_usd > 0);
  const max = Math.max(...spent.map((a) => a.cost_usd), 0);
  const total = spent.reduce((s, a) => s + a.cost_usd, 0);
  const free = paid.length - spent.length;

  return (
    <Panel title="AI spend by agent" icon={CircleDollarSign} hint={`${fmtMetric(total, "usd")} in the ${windowLabel}; agents without a model cost $0`} className={className}>
      {spent.length === 0 ? (
        <p className="py-4 text-center text-sm text-muted-foreground">No model calls in this window.</p>
      ) : (
        <ul className="space-y-2" aria-label="AI spend per agent">
          {spent.map((a) => {
            const share = max > 0 ? a.cost_usd / max : 0;
            return (
              <li key={a.key}>
                <Link
                  href={`/agents/${a.key}`}
                  className="group block rounded-sm py-0.5 focus-visible:outline-2 focus-visible:outline-primary"
                  title={`${AGENT_INFO[a.key].name}: ${fmtMetric(a.cost_usd, "usd")}, ${fmtTokens(a.tokens)} tokens, ${a.actions.toLocaleString("en-GB")} actions`}
                >
                  <span className="flex items-baseline justify-between gap-2 text-xs">
                    <span className="truncate group-hover:text-primary group-hover:underline">{AGENT_INFO[a.key].name}</span>
                    <span className="shrink-0 font-semibold tabular-nums">{fmtMetric(a.cost_usd, "usd")}</span>
                  </span>
                  <span className="mt-1 block h-2 rounded-full bg-muted">
                    <span
                      className="block h-full rounded-full bg-primary transition-opacity group-hover:opacity-80"
                      style={{ width: `${Math.max(share * 100, 2)}%` }}
                    />
                  </span>
                </Link>
              </li>
            );
          })}
        </ul>
      )}
      {free > 0 && spent.length > 0 && (
        <p className="mt-3 text-xs text-muted-foreground">{free} other AI agent{free === 1 ? "" : "s"} made no paid call in this window.</p>
      )}
    </Panel>
  );
}
