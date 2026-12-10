import Link from "next/link";
import { AlertTriangle, CheckCircle2, CircleSlash, OctagonAlert } from "lucide-react";
import type { AgentKey, AgentSummary, HealthState } from "@/lib/api/models";
import { AGENT_INFO, HEALTH_TONE } from "@/lib/domain/agents";
import { timeAgo } from "@/lib/format";
import { Panel } from "@/components/panel";
import { ToneBadge } from "@/components/tone-badge";
import { AgentIcon } from "@/components/agents/agent-icon";

const ORDER: Record<HealthState, number> = { failing: 0, degraded: 1, attention: 2, idle: 3, healthy: 4 };

/** The first thing an operator needs: which agents are not well, and why. Healthy agents are only counted. */
export function AttentionPanel({ agents, hrefs, now, className }: {
  agents: AgentSummary[];
  hrefs: Record<AgentKey, string>;
  now: number;
  className?: string;
}) {
  const problems = agents.filter((a) => a.health.state !== "healthy" && a.health.state !== "idle")
    .sort((a, b) => ORDER[a.health.state] - ORDER[b.health.state]);
  const healthy = agents.filter((a) => a.health.state === "healthy").length;
  const idle = agents.filter((a) => a.health.state === "idle").length;

  return (
    <Panel
      title="Needs attention"
      icon={problems.length ? AlertTriangle : CheckCircle2}
      hint={`${healthy} healthy · ${problems.length} need a look · ${idle} idle in this window`}
      className={className}
    >
      {problems.length === 0 ? (
        <p className="flex items-center gap-2 rounded-md bg-success-soft px-3 py-4 text-sm text-success">
          <CheckCircle2 className="size-4" aria-hidden /> Every agent that ran is healthy.
        </p>
      ) : (
        <ul className="space-y-2">
          {problems.map((a) => {
            const bad = a.health.state === "failing";
            const Icon = bad ? OctagonAlert : AlertTriangle;
            return (
              <li key={a.key} className="rounded-md border bg-surface p-2.5">
                <div className="flex items-center gap-2">
                  <AgentIcon agent={a.key} />
                  <Link href={`/agents/${a.key}`} className="min-w-0 flex-1 truncate text-sm font-semibold hover:text-primary hover:underline">
                    {AGENT_INFO[a.key].name}
                  </Link>
                  <ToneBadge tone={HEALTH_TONE[a.health.state]}>
                    <Icon className="mr-1 size-3" aria-hidden />
                    {a.health.label}
                  </ToneBadge>
                </div>
                <p className="mt-1.5 flex items-center justify-between gap-2 text-xs text-muted-foreground">
                  <span className="truncate">
                    {a.errors > 0 && `${a.errors} error${a.errors === 1 ? "" : "s"} logged · `}
                    {a.warnings > 0 && `${a.warnings} warning${a.warnings === 1 ? "" : "s"} · `}
                    {a.last_at ? `last active ${timeAgo(a.last_at, now)}` : "never run"}
                  </span>
                  <Link href={hrefs[a.key]} className="shrink-0 font-medium text-primary hover:underline">See actions</Link>
                </p>
              </li>
            );
          })}
        </ul>
      )}
      {idle > 0 && (
        <p className="mt-3 flex items-center gap-1.5 text-xs text-muted-foreground">
          <CircleSlash className="size-3.5" aria-hidden />
          Idle: {agents.filter((a) => a.health.state === "idle").map((a) => AGENT_INFO[a.key].name).join(", ")}
        </p>
      )}
    </Panel>
  );
}
