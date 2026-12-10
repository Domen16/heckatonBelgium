import type { Metadata } from "next";
import { api, toResult, unwrap } from "@/lib/api/server";
import type { AgentActivity, AgentKey, AgentsOverview } from "@/lib/api/models";
import { AGENT_KEYS, isAgentKey } from "@/lib/domain/agents";
import { PageHeader } from "@/components/page-header";
import { ErrorPanel } from "@/components/error-panel";
import { PillTabs, hrefWith } from "@/components/pill-tabs";
import { KpiTiles } from "./kpi-tiles";
import { PipelineMap } from "./pipeline-map";
import { Panel } from "@/components/panel";
import { HandoffMap } from "@/components/agents/handoff-map";
import { Workflow } from "lucide-react";
import { ActivityHeatmap } from "./activity-heatmap";
import { StageBoard } from "./stage-board";
import { AttentionPanel } from "./attention-panel";
import { SpendBars } from "./spend-bars";
import { ActivityLog } from "./activity-log";
import { AgentFilter } from "./agent-filter";

export const metadata: Metadata = { title: "Agents" };

const WINDOWS = [
  { days: 1, label: "24 hours" },
  { days: 7, label: "7 days" },
  { days: 30, label: "30 days" },
] as const;

export default async function AgentsPage({ searchParams }: PageProps<"/agents">) {
  const sp = await searchParams;
  const days = WINDOWS.find((w) => String(w.days) === sp.days)?.days ?? 7;
  const agent = isAgentKey(sp.agent) ? sp.agent : undefined;
  const problems = sp.problems === "1";
  const before = typeof sp.before === "string" && !Number.isNaN(Date.parse(sp.before)) ? sp.before : undefined;

  const [o, act] = await Promise.all([
    toResult(() => unwrap<AgentsOverview>(api().GET("/agents", { params: { query: { days } } }))),
    toResult(() =>
      unwrap<AgentActivity>(
        api().GET("/agents/activity", { params: { query: { days, agent, problems, before, limit: 50 } } }),
      ),
    ),
  ]);
  if (!o.ok) {
    return (
      <ErrorPanel
        title={o.status === 403 ? "Agent operations are for administrators" : "Could not load agent operations"}
        message={o.message}
      />
    );
  }
  if (!act.ok) return <ErrorPanel title="Could not load agent activity" message={act.message} />;

  // Filters live in the URL, so a view can be reloaded or shared.
  const current = { days: days === 7 ? undefined : String(days), agent, problems: problems ? "1" : undefined };
  const href = (patch: Record<string, string | undefined>, anchor = "") => hrefWith("/agents", current, { before: undefined, ...patch }) + anchor;
  const hrefs = Object.fromEntries(AGENT_KEYS.map((k) => [k, href({ agent: k }, "#activity")])) as Record<AgentKey, string>;
  const counts = Object.fromEntries(o.data.agents.map((a) => [a.key, a.actions])) as Record<AgentKey, number>;
  const windowLabel = WINDOWS.find((w) => w.days === days)!.label;
  const now = Date.parse(o.data.now);

  return (
    <div data-wide>
      <PageHeader
        title="Agents"
        description="What each agent did, whether it is well, and what it cost. Read-only: built from the logs the agents already write."
        actions={
          <PillTabs
            label="Time window"
            tabs={WINDOWS.map((w) => ({ href: href({ days: w.days === 7 ? undefined : String(w.days) }), active: w.days === days, label: w.label }))}
          />
        }
      />

      <KpiTiles o={o.data} windowLabel={`last ${windowLabel}`} />

      {/* A dashboard: what needs a look and how the agents connect side by side, then spend next to when they acted,
          then every agent in its pipeline stage, then the full activity log. Phones get the same blocks stacked. */}
      <div className="grid gap-4 lg:grid-cols-12">
        {/* two columns that stack on their own, so a short card never stretches to a tall neighbour */}
        <div className="flex flex-col gap-4 lg:col-span-4">
          <AttentionPanel agents={o.data.agents} hrefs={hrefs} now={now} />
          <SpendBars agents={o.data.agents} windowLabel={`last ${windowLabel}`} />
        </div>
        <div className="flex min-w-0 flex-col gap-4 lg:col-span-8">
          <Panel
            title="How the agents work together"
            icon={Workflow}
            hint="Each arrow is a hand-off; dashed arrows are checks. Point at an agent to see what it gets and passes on, click it to open its page and run it."
            className="hidden lg:block"
          >
            <HandoffMap agents={o.data.agents} focus={agent} />
          </Panel>
          <div className="lg:hidden">
            <PipelineMap agents={o.data.agents} hrefs={hrefs} selected={agent} />
          </div>
          <ActivityHeatmap heat={o.data.heat} order={AGENT_KEYS} hrefs={hrefs} />
        </div>

        <div className="lg:col-span-12">
          <StageBoard agents={o.data.agents} hrefs={hrefs} selected={agent} now={now} />
        </div>

        <div className="lg:col-span-12">
        <ActivityLog
          activity={act.data}
          agent={agent}
          olderHref={act.data.next_before ? hrefWith("/agents", current, { before: act.data.next_before }) + "#activity" : null}
          newestHref={before ? href({}, "#activity") : null}
          filters={
            <>
              <AgentFilter value={agent} hrefs={hrefs} allHref={href({ agent: undefined }, "#activity")} counts={counts} />
              <PillTabs
                label="Outcome"
                tabs={[
                  { href: href({ problems: undefined }, "#activity"), active: !problems, label: "All actions" },
                  { href: href({ problems: "1" }, "#activity"), active: problems, label: "Warnings and errors" },
                ]}
              />
            </>
          }
        />
        </div>
      </div>
    </div>
  );
}
