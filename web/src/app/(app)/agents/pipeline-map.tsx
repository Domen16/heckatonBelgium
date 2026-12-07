import Link from "next/link";
import { ChevronRight, Workflow } from "lucide-react";
import type { AgentKey, AgentSummary } from "@/lib/api/models";
import { AGENT_INFO, HEALTH_TONE, STAGES } from "@/lib/domain/agents";
import { Panel } from "@/components/panel";
import { TONE_BAR } from "@/components/tone-badge";
import { AgentIcon } from "@/components/agents/agent-icon";
import { cn } from "@/lib/utils";

/**
 * How the agents hand work to each other, left to right, with what each did in the window.
 * A node links to that agent's actions in the log below.
 */
export function PipelineMap({ agents, hrefs, selected }: { agents: AgentSummary[]; hrefs: Record<AgentKey, string>; selected?: string }) {
  return (
    <Panel title="How the agents work together" icon={Workflow} hint="Data flows left to right. Numbers are actions in the chosen window; click an agent to see its actions.">
      <ol className="grid gap-3 lg:grid-cols-5 lg:gap-5">
        {STAGES.map((s, i) => (
          <li key={s.key} className="relative">
            {i < STAGES.length - 1 && (
              <ChevronRight className="absolute top-1 -right-4 hidden size-4 text-muted-foreground lg:block" aria-hidden />
            )}
            <p className="text-xs font-semibold tracking-wide text-muted-foreground uppercase">{s.label}</p>
            <p className="mb-2 text-xs text-muted-foreground">{s.hint}</p>
            <ul className="space-y-1.5">
              {agents
                .filter((a) => AGENT_INFO[a.key].stage === s.key)
                .map((a) => {
                  const tone = HEALTH_TONE[a.health.state];
                  return (
                    <li key={a.key}>
                      <Link
                        href={hrefs[a.key]}
                        className={cn(
                          "flex items-center gap-2 rounded-md border bg-surface px-2 py-1.5 text-sm transition-colors hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none",
                          selected === a.key && "border-primary ring-1 ring-primary",
                          a.actions === 0 && "opacity-70",
                        )}
                      >
                        <AgentIcon agent={a.key} className="size-6" />
                        <span className="min-w-0 flex-1">
                          <span className="block truncate font-medium">{AGENT_INFO[a.key].name}</span>
                          <span className="flex items-center gap-1 text-xs text-muted-foreground">
                            <span className={cn("size-1.5 rounded-full", TONE_BAR[tone])} aria-hidden />
                            {a.health.state === "healthy" || a.health.state === "idle" ? a.health.label : "Needs a look"}
                          </span>
                        </span>
                        <span className="text-sm font-semibold tabular-nums">{a.actions.toLocaleString("en-GB")}</span>
                      </Link>
                    </li>
                  );
                })}
            </ul>
          </li>
        ))}
      </ol>
    </Panel>
  );
}
