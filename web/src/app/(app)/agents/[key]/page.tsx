import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { ArrowLeft, ArrowRight, ExternalLink, Gauge, Share2 } from "lucide-react";
import { api, toResult, unwrap } from "@/lib/api/server";
import type { AgentActivity, AgentJobDef, AgentJobs, AgentsOverview } from "@/lib/api/models";
import { AGENT_INFO, fmtMetric, fmtTokens, HEALTH_TONE, isAgentKey, STAGES } from "@/lib/domain/agents";
import { AGENT_OUTPUTS, ALSO_VERIFIED, downstream, upstream, type Handoff } from "@/lib/domain/agent-flow";
import { fmtDateTime, timeAgo } from "@/lib/format";
import { BackLink } from "@/components/back-link";
import { ErrorPanel } from "@/components/error-panel";
import { Panel } from "@/components/panel";
import { ToneBadge } from "@/components/tone-badge";
import { AgentIcon } from "@/components/agents/agent-icon";
import { HandoffMap } from "@/components/agents/handoff-map";
import { ActivityLog } from "../activity-log";
import { RunPanel } from "./run-panel";

export async function generateMetadata({ params }: PageProps<"/agents/[key]">): Promise<Metadata> {
  const { key } = await params;
  return { title: isAgentKey(key) ? AGENT_INFO[key].name : "Agent" };
}

function Stat({ label, value, sub }: { label: string; value: string; sub?: string }) {
  return (
    <div className="rounded-lg border bg-card p-3 shadow-xs">
      <p className="text-xs text-muted-foreground">{label}</p>
      <p className="mt-0.5 text-xl font-semibold tabular-nums">{value}</p>
      {sub && <p className="text-xs text-muted-foreground">{sub}</p>}
    </div>
  );
}

function Links({ list, side }: { list: Handoff[]; side: "from" | "to" }) {
  if (!list.length) return <p className="text-sm text-muted-foreground">{side === "from" ? "Starts the chain." : "Ends the chain."}</p>;
  return (
    <ul className="space-y-1.5">
      {list.map((h) => {
        const k = h[side];
        return (
          <li key={k}>
            <Link href={`/agents/${k}`} className="flex items-center gap-2 rounded-md border bg-surface px-2 py-1.5 text-sm hover:border-primary hover:bg-accent">
              <AgentIcon agent={k} className="size-6" />
              <span className="min-w-0 flex-1">
                <span className="block truncate font-medium">{AGENT_INFO[k].name}</span>
                <span className="block truncate text-xs text-muted-foreground">
                  {h.kind === "check" ? (side === "to" ? "checks " : "is checked on ") : ""}
                  {h.what}
                </span>
              </span>
            </Link>
          </li>
        );
      })}
    </ul>
  );
}

/** One agent: what it does, who it works with, how it is doing, what it did, and a way to start it. */
export default async function AgentPage({ params }: PageProps<"/agents/[key]">) {
  const { key } = await params;
  if (!isAgentKey(key)) notFound();
  const info = AGENT_INFO[key];

  const [o, act, jobs, cat] = await Promise.all([
    toResult(() => unwrap<AgentsOverview>(api().GET("/agents", { params: { query: { days: 7 } } }))),
    toResult(() => unwrap<AgentActivity>(api().GET("/agents/activity", { params: { query: { days: 30, agent: key, limit: 15 } } }))),
    toResult(() => unwrap<AgentJobs>(api().GET("/agents/jobs", { params: { query: { agent: key, limit: 8 } } }))),
    toResult(() => unwrap<{ jobs: AgentJobDef[] }>(api().GET("/agents/jobs/catalogue"))),
  ]);
  if (!o.ok) {
    return (
      <ErrorPanel title={o.status === 403 ? "Agent pages are for administrators" : "Could not load the agent"} message={o.message} />
    );
  }
  const me = o.data.agents.find((a) => a.key === key);
  if (!me) notFound();
  const now = Date.parse(o.data.now);
  const stage = STAGES.find((s) => s.key === info.stage)!;
  const ups = upstream(key);
  const downs = downstream(key);

  return (
    <div data-wide>
      <BackLink href="/agents">All agents</BackLink>
      <header className="mb-5 flex flex-col gap-3 sm:flex-row sm:items-start">
        <AgentIcon agent={key} className="size-11 rounded-lg [&_svg]:size-5" />
        <div className="min-w-0 flex-1">
          <h1 className="font-heading text-2xl font-semibold tracking-tight">{info.name}</h1>
          <p className="mt-0.5 text-sm text-muted-foreground">{info.does}</p>
          <div className="mt-2 flex flex-wrap gap-1.5">
            <ToneBadge tone={HEALTH_TONE[me.health.state]}>{me.health.label}</ToneBadge>
            <ToneBadge tone="neutral">Stage: {stage.label}</ToneBadge>
            <ToneBadge tone={info.llm ? "info" : "success"}>{info.llm ? "Uses AI, every sentence checked" : "No AI, $0"}</ToneBadge>
          </div>
        </div>
      </header>

      <div className="mb-4 grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Stat label="Actions, last 7 days" value={me.actions.toLocaleString("en-GB")} sub={`${me.warnings} warnings · ${me.errors} errors`} />
        <Stat
          label="Last active"
          value={me.last_at ? timeAgo(me.last_at, now) : "Never"}
          sub={me.last_at ? fmtDateTime(me.last_at) : undefined}
        />
        <Stat label="AI cost, last 7 days" value={fmtMetric(me.cost_usd, "usd")} sub={info.llm ? `${fmtTokens(me.tokens)} tokens` : "does not call a model"} />
        <Stat
          label="AI spend today, all agents"
          value={fmtMetric(o.data.totals.today_usd, "usd")}
          sub={`of the ${fmtMetric(o.data.totals.daily_budget_usd, "usd")} daily budget`}
        />
      </div>

      <div className="grid gap-4 lg:grid-cols-3">
        <div className="space-y-4 lg:col-span-2">
          <Panel title="Who it works with" icon={Share2} hint="Work flows from left to right. Click an agent to open its page.">
            <div className="grid items-start gap-3 sm:grid-cols-[1fr_auto_1fr]">
              <div>
                <h3 className="mb-1.5 flex items-center gap-1 text-xs font-semibold text-muted-foreground">
                  <ArrowLeft className="size-3.5" aria-hidden /> Gets work from
                </h3>
                <Links list={ups} side="from" />
              </div>
              <div className="hidden self-center sm:block">
                <AgentIcon agent={key} className="size-10 ring-2 ring-primary [&_svg]:size-5" />
              </div>
              <div>
                <h3 className="mb-1.5 flex items-center gap-1 text-xs font-semibold text-muted-foreground">
                  Hands work to <ArrowRight className="size-3.5" aria-hidden />
                </h3>
                <Links list={downs} side="to" />
              </div>
            </div>
            {ALSO_VERIFIED.includes(key) && (
              <p className="mt-3 text-xs text-muted-foreground">
                Every sentence it writes is also checked by the{" "}
                <Link href="/agents/verifier" className="text-primary hover:underline">Verifier</Link> before anyone sees it.
              </p>
            )}
            <div className="mt-4 hidden border-t pt-4 lg:block">
              <HandoffMap agents={o.data.agents} focus={key} />
            </div>
          </Panel>

          {act.ok ? (
            <ActivityLog
              activity={act.data}
              agent={key}
              filters={<span className="text-xs text-muted-foreground">Last 30 days, newest first.</span>}
              olderHref={act.data.total > act.data.items.length ? `/agents?agent=${key}&days=30#activity` : null}
              newestHref={null}
            />
          ) : (
            <ErrorPanel title="Could not load its activity" message={act.message} />
          )}
        </div>

        <div className="space-y-4">
          {jobs.ok && cat.ok ? (
            <RunPanel
              agent={key}
              defs={cat.data.jobs.filter((j) => j.agent === key)}
              initial={jobs.data}
              budget={{ today: o.data.totals.today_usd, cap: o.data.totals.daily_budget_usd }}
              now={now}
            />
          ) : (
            <ErrorPanel
              title="Could not load its jobs"
              message={(!jobs.ok ? jobs.message : !cat.ok ? cat.message : "") + " Has migration 49 (agent_jobs) been applied?"}
            />
          )}

          <Panel title="Where its work shows up" icon={ExternalLink}>
            <ul className="space-y-1">
              {AGENT_OUTPUTS[key].map((l) => (
                <li key={l.href}>
                  <Link href={l.href} className="inline-flex items-center gap-1 text-sm text-primary hover:underline">
                    {l.label} <ArrowRight className="size-3.5" aria-hidden />
                  </Link>
                </li>
              ))}
            </ul>
          </Panel>

          {me.metrics.length > 0 && (
            <Panel title="Its numbers, last 7 days" icon={Gauge}>
              <dl className="space-y-1 text-sm">
                {me.metrics.map((m) => (
                  <div key={m.label} className="flex justify-between gap-2">
                    <dt className="text-muted-foreground">{m.label}</dt>
                    <dd className="font-semibold tabular-nums">{fmtMetric(m.value, m.unit)}</dd>
                  </div>
                ))}
              </dl>
            </Panel>
          )}
        </div>
      </div>
    </div>
  );
}
