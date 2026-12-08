import Link from "next/link";
import { ArrowRight, Bot } from "lucide-react";
import type { AgentKey, AgentSummary } from "@/lib/api/models";
import { AGENT_INFO, fmtMetric, fmtTokens, HEALTH_TONE } from "@/lib/domain/agents";
import { fmtDateTime, timeAgo } from "@/lib/format";
import { Panel } from "@/components/panel";
import { ToneBadge } from "@/components/tone-badge";
import { AgentIcon } from "@/components/agents/agent-icon";
import { cn } from "@/lib/utils";

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <dt className="text-[0.7rem] text-muted-foreground">{label}</dt>
      <dd className="font-semibold tabular-nums">{value}</dd>
    </div>
  );
}

/** One card per agent: what it is for, whether it is well, and the numbers that say how well. */
export function AgentRoster({ agents, hrefs, selected, now }: { agents: AgentSummary[]; hrefs: Record<AgentKey, string>; selected?: string; now: number }) {
  return (
    <Panel title="Agents" icon={Bot} hint="Health covers the chosen window. “Needs a look”: an error, or more than a quarter of actions with a warning.">
      <ul className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
        {agents.map((a) => {
          const info = AGENT_INFO[a.key];
          return (
            <li
              key={a.key}
              className={cn("flex flex-col rounded-lg border bg-surface p-3", selected === a.key && "border-primary ring-1 ring-primary")}
            >
              <div className="flex items-start gap-2">
                <AgentIcon agent={a.key} />
                <div className="min-w-0 flex-1">
                  <h3 className="text-sm font-semibold">
                    <Link href={`/agents/${a.key}`} className="hover:text-primary hover:underline">{info.name}</Link>
                  </h3>
                  <p className="text-xs text-muted-foreground">{info.does}</p>
                </div>
                <ToneBadge tone={HEALTH_TONE[a.health.state]}>{a.health.label}</ToneBadge>
              </div>

              <dl className="mt-3 grid grid-cols-3 gap-2 text-sm">
                <Stat label="Actions" value={a.actions.toLocaleString("en-GB")} />
                {info.llm ? (
                  <>
                    <Stat label="AI cost" value={fmtMetric(a.cost_usd, "usd")} />
                    <Stat label="Tokens" value={fmtTokens(a.tokens)} />
                  </>
                ) : (
                  <>
                    <Stat label="Warnings" value={String(a.warnings)} />
                    <Stat label="Errors" value={String(a.errors)} />
                  </>
                )}
              </dl>

              {a.metrics.length > 0 && (
                <dl className="mt-2 space-y-0.5 border-t pt-2 text-xs">
                  {a.metrics.map((m) => (
                    <div key={m.label} className="flex justify-between gap-2">
                      <dt className="text-muted-foreground">{m.label}</dt>
                      <dd className="font-medium tabular-nums">{fmtMetric(m.value, m.unit)}</dd>
                    </div>
                  ))}
                </dl>
              )}

              <div className="mt-auto flex items-center gap-2 pt-3 text-xs text-muted-foreground">
                <span className="min-w-0 flex-1 truncate" title={a.last_at ? fmtDateTime(a.last_at) : undefined}>
                  {a.last_at ? `Last active ${timeAgo(a.last_at, now)}` : "Never run"}
                </span>
                {a.actions > 0 && (
                  <Link href={hrefs[a.key]} className="inline-flex items-center gap-0.5 font-medium text-primary hover:underline">
                    Activity <ArrowRight className="size-3" aria-hidden />
                  </Link>
                )}
                <Link href={`/agents/${a.key}`} className="inline-flex items-center gap-0.5 font-medium text-primary hover:underline">
                  Open <ArrowRight className="size-3" aria-hidden />
                </Link>
              </div>
            </li>
          );
        })}
      </ul>
    </Panel>
  );
}
