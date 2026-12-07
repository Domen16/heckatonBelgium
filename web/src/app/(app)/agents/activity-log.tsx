import Link from "next/link";
import { History } from "lucide-react";
import type { AgentActivity, AgentEvent, AgentKey, Severity } from "@/lib/api/models";
import { AGENT_INFO, eventHref, fmtMetric, fmtTokens, OUTCOME_TONE } from "@/lib/domain/agents";
import { fmtDate, fmtDateTime, fmtTime } from "@/lib/format";
import { Panel } from "@/components/panel";
import { ToneBadge } from "@/components/tone-badge";
import { SeverityBadge } from "@/components/severity-badge";
import { AgentIcon } from "@/components/agents/agent-icon";

function Badge({ e }: { e: AgentEvent }) {
  if (!e.badge) return null;
  if (e.agent === "detector") return <SeverityBadge severity={e.badge as Severity} />;
  return <ToneBadge tone={OUTCOME_TONE[e.outcome]}>{e.badge}</ToneBadge>;
}

function Row({ e }: { e: AgentEvent }) {
  const href = eventHref(e);
  return (
    <li className="flex gap-3 py-2.5">
      <time dateTime={e.at} title={fmtDateTime(e.at)} className="w-11 shrink-0 pt-1 text-xs text-muted-foreground tabular-nums">
        {fmtTime(e.at)}
      </time>
      <AgentIcon agent={e.agent} className="mt-0.5 size-6" />
      <div className="min-w-0 flex-1">
        <p className="text-[0.7rem] font-medium text-muted-foreground">{AGENT_INFO[e.agent].name}</p>
        <p className="text-sm leading-snug break-words">
          {href ? (
            <Link href={href} className="hover:text-primary hover:underline">
              {e.title}
            </Link>
          ) : (
            e.title
          )}
        </p>
        {e.detail && <p className="mt-0.5 text-xs break-words text-muted-foreground">{e.detail}</p>}
      </div>
      <div className="flex shrink-0 flex-col items-end gap-1">
        <Badge e={e} />
        {e.cost_usd > 0 && (
          <span className="text-[0.7rem] text-muted-foreground tabular-nums" title={e.tokens ? `${e.tokens.toLocaleString("en-GB")} tokens` : undefined}>
            {fmtMetric(e.cost_usd, "usd")}
            {e.tokens > 0 && ` · ${fmtTokens(e.tokens)}`}
          </span>
        )}
      </div>
    </li>
  );
}

/** Every action of every agent, newest first, grouped by day (UTC). */
export function ActivityLog({
  activity,
  agent,
  filters,
  olderHref,
  newestHref,
}: {
  activity: AgentActivity;
  agent?: AgentKey;
  filters: React.ReactNode;
  olderHref: string | null;
  newestHref: string | null;
}) {
  const days: [string, AgentEvent[]][] = [];
  for (const e of activity.items) {
    const d = fmtDate(e.at);
    if (days.at(-1)?.[0] !== d) days.push([d, []]);
    days.at(-1)![1].push(e);
  }
  return (
    <Panel
      title={agent ? `Activity: ${AGENT_INFO[agent].name}` : "Activity"}
      icon={History}
      hint={`${activity.total.toLocaleString("en-GB")} action${activity.total === 1 ? "" : "s"} match. Click an action for its step-by-step trace or its source.`}
    >
      <div id="activity" className="mb-2 flex scroll-mt-16 flex-wrap items-center gap-2">
        {filters}
      </div>
      {days.length === 0 ? (
        <p className="py-6 text-center text-sm text-muted-foreground">Nothing in this window.</p>
      ) : (
        days.map(([d, evs]) => (
          <section key={d}>
            <h3 className="sticky top-12 z-[1] -mx-1 bg-card px-1 pt-3 pb-1 text-xs font-semibold text-muted-foreground">{d}</h3>
            <ul className="divide-y">
              {evs.map((e) => (
                <Row key={e.key} e={e} />
              ))}
            </ul>
          </section>
        ))
      )}
      {(olderHref || newestHref) && (
        <div className="mt-3 flex justify-between border-t pt-3 text-sm">
          {newestHref ? <Link href={newestHref} className="text-primary hover:underline">← Newest</Link> : <span />}
          {olderHref && <Link href={olderHref} className="text-primary hover:underline">Older →</Link>}
        </div>
      )}
    </Panel>
  );
}
