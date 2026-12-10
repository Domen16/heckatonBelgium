import Link from "next/link";
import { ArrowRight, Bot } from "lucide-react";
import type { AgentKey, AgentSummary } from "@/lib/api/models";
import { AGENT_INFO, fmtMetric, fmtTokens, HEALTH_TONE, STAGES } from "@/lib/domain/agents";
import { fmtDateTime, timeAgo } from "@/lib/format";
import { Panel } from "@/components/panel";
import { ToneBadge } from "@/components/tone-badge";
import { AgentIcon } from "@/components/agents/agent-icon";
import { cn } from "@/lib/utils";

function Num({ label, value }: { label: string; value: string }) {
  return (
    <div className="min-w-0">
      <dt className="truncate text-[0.65rem] text-muted-foreground">{label}</dt>
      <dd className="text-sm font-semibold tabular-nums">{value}</dd>
    </div>
  );
}

function Tile({ a, href, selected, now }: { a: AgentSummary; href: string; selected: boolean; now: number }) {
  const info = AGENT_INFO[a.key];
  const top = a.metrics[0];
  return (
    <li className={cn("flex flex-col rounded-md border bg-card p-3 shadow-xs", selected && "border-primary ring-1 ring-primary")}>
      <div className="flex items-start gap-2">
        <AgentIcon agent={a.key} />
        <div className="min-w-0 flex-1">
          <h4 className="text-sm leading-tight font-semibold">
            <Link href={`/agents/${a.key}`} className="hover:text-primary hover:underline" title={info.does}>{info.name}</Link>
          </h4>
          <ToneBadge tone={HEALTH_TONE[a.health.state]} className="mt-1">{a.health.label}</ToneBadge>
        </div>
      </div>
      <dl className="mt-2.5 grid grid-cols-3 gap-2">
        <Num label="Actions" value={a.actions.toLocaleString("en-GB")} />
        {info.llm ? (
          <>
            <Num label="AI cost" value={fmtMetric(a.cost_usd, "usd")} />
            <Num label="Tokens" value={fmtTokens(a.tokens)} />
          </>
        ) : (
          <>
            <Num label="Warnings" value={String(a.warnings)} />
            <Num label="Errors logged" value={String(a.errors)} />
          </>
        )}
      </dl>
      {top && (
        <p className="mt-2 flex justify-between gap-2 border-t pt-2 text-xs" title={a.metrics.map((m) => `${m.label}: ${fmtMetric(m.value, m.unit)}`).join("\n")}>
          <span className="truncate text-muted-foreground">{top.label}</span>
          <span className="shrink-0 font-medium tabular-nums">{fmtMetric(top.value, top.unit)}</span>
        </p>
      )}
      <div className="mt-auto flex items-center gap-2 pt-2 text-xs text-muted-foreground">
        <span className="min-w-0 flex-1 truncate" title={a.last_at ? fmtDateTime(a.last_at) : undefined}>
          {a.last_at ? timeAgo(a.last_at, now) : "Never run"}
        </span>
        {a.actions > 0 && <Link href={href} className="font-medium text-primary hover:underline">Activity</Link>}
        <Link href={`/agents/${a.key}`} className="inline-flex items-center gap-0.5 font-medium text-primary hover:underline">
          Open <ArrowRight className="size-3" aria-hidden />
        </Link>
      </div>
    </li>
  );
}

/** The agents split into the five pipeline stages, each a band of its own, so the roster reads as sections, not a list. */
export function StageBoard({ agents, hrefs, selected, now }: { agents: AgentSummary[]; hrefs: Record<AgentKey, string>; selected?: string; now: number }) {
  return (
    <Panel title="Agents by stage" icon={Bot} hint="Data flows top to bottom. Health covers the chosen window; hover a name for what the agent does.">
      <div className="space-y-3">
        {STAGES.map((st, i) => {
          const list = agents.filter((a) => AGENT_INFO[a.key].stage === st.key);
          if (!list.length) return null;
          const bad = list.filter((a) => a.health.state !== "healthy" && a.health.state !== "idle").length;
          return (
            <section key={st.key} className="grid gap-3 rounded-lg border bg-surface p-3 lg:grid-cols-[11rem_1fr]">
              <header className="flex items-start gap-2 lg:flex-col lg:gap-1">
                <span className="flex size-6 shrink-0 items-center justify-center rounded-full bg-primary/10 text-xs font-semibold text-primary">{i + 1}</span>
                <div className="min-w-0">
                  <h3 className="text-sm font-semibold">{st.label}</h3>
                  <p className="text-xs text-muted-foreground">{st.hint}</p>
                  <p className="mt-1 text-xs text-muted-foreground">
                    {list.length} agent{list.length === 1 ? "" : "s"}{bad ? ` · ${bad} need${bad === 1 ? "s" : ""} a look` : ""}
                  </p>
                </div>
              </header>
              <ul className="grid gap-2 sm:grid-cols-2 xl:grid-cols-3 2xl:grid-cols-4">
                {list.map((a) => (
                  <Tile key={a.key} a={a} href={hrefs[a.key]} selected={selected === a.key} now={now} />
                ))}
              </ul>
            </section>
          );
        })}
      </div>
    </Panel>
  );
}
