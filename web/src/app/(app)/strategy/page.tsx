import type { Metadata } from "next";
import Link from "next/link";
import { BriefcaseBusiness, FileText, Gauge, Info, LayoutGrid, ListChecks, Sparkles, Target } from "lucide-react";
import { api, can, getMe, toResult, unwrap } from "@/lib/api/server";
import { PageHeader } from "@/components/page-header";
import { MadeBy } from "@/components/agents/made-by";
import { StatTiles } from "@/components/area/stat-tiles";
import { Panel } from "@/components/panel";
import { PillTabs, hrefWith } from "@/components/pill-tabs";
import { UnderlineTabs } from "@/components/underline-tabs";
import { ErrorPanel } from "@/components/error-panel";
import { EmptyState } from "@/components/empty-state";
import { ToneBadge } from "@/components/tone-badge";
import { fmtDateTime, fmtUsd } from "@/lib/format";
import { fixMojibake } from "@/lib/text";
import {
  HORIZON, KIND, LEVEL_TONE, STATUS, stripCards,
  type EvidenceStatus, type Horizon, type StrategyBriefing, type StrategyItems, type StrategyKind, type StrategyOverview,
} from "@/lib/domain/strategy";
import { ImpactMatrix, StatusLabel, StrategyCard } from "./parts";

export const metadata: Metadata = { title: "Strategic impact" };

const str = (v: string | string[] | undefined) => (typeof v === "string" ? v : undefined);
const KINDS: StrategyKind[] = ["risk", "opportunity", "watch"];
const HORIZONS: Horizon[] = ["now", "months", "years"];

export default async function StrategyPage({ searchParams }: PageProps<"/strategy">) {
  const sp = await searchParams;
  const view = sp.view === "briefing" ? "briefing" : "dashboard";
  const me = await getMe();
  return (
    <div data-full>
      <PageHeader
        title="Strategic impact"
        description={
          <>
            What the verified market, regulatory, company, grid and geopolitical intelligence could mean for a TSO like Elia: business areas touched, cross-source patterns, risks and opportunities, and what to look into.
            <MadeBy agents={["strategy", "verifier"]} linkable={can(me, "manage_users")} className="mt-2" />
          </>
        }
        actions={
          <Link href="/reports" className="inline-flex items-center gap-1.5 rounded-md border px-3 py-1.5 text-sm hover:bg-accent">
            <FileText className="size-4" aria-hidden /> Weekly report and recommendation status
          </Link>
        }
      />
      <UnderlineTabs
        label="Strategic impact views"
        tabs={[
          { href: "/strategy", label: "Dashboard", icon: LayoutGrid, active: view === "dashboard" },
          { href: "/strategy?view=briefing", label: "Executive briefing", icon: FileText, active: view === "briefing" },
        ]}
      />
      {view === "briefing" ? <Briefing /> : <Dashboard sp={sp} />}
    </div>
  );
}

function Legend({ labels }: { labels: Record<string, string> }) {
  return (
    <Panel title="How to read this" icon={Info}>
      <ul className="space-y-2 text-xs">
        {(Object.keys(STATUS) as EvidenceStatus[]).map((s) => (
          <li key={s} className="flex gap-2">
            <StatusLabel status={s} className="shrink-0" />
            <span className="text-muted-foreground">{labels[s]}</span>
          </li>
        ))}
      </ul>
      <p className="mt-3 text-xs text-muted-foreground">No euro exposure is estimated, and nothing about Elia&apos;s internal plans or organisation is assumed.</p>
    </Panel>
  );
}

async function Dashboard({ sp }: { sp: Record<string, string | string[] | undefined> }) {
  const kind = KINDS.find((k) => k === sp.kind);
  const horizon = HORIZONS.find((h) => h === sp.horizon);
  const area = str(sp.area);
  const department = str(sp.department);
  const cur = { kind, horizon, area, department };
  const [ov, items] = await Promise.all([
    toResult(() => unwrap<StrategyOverview>(api().GET("/strategy/overview"))),
    toResult(() => unwrap<StrategyItems>(api().GET("/strategy/items", { params: { query: { kind, horizon, area, department, limit: 100 } } }))),
  ]);
  if (!ov.ok) return <ErrorPanel title="Could not load the strategic overview" message={ov.message} />;
  if (!items.ok) return <ErrorPanel title="Could not load the strategic items" message={items.message} />;
  const o = ov.data;
  if (!o.run) {
    return <EmptyState icon={Target} title="No strategic analysis yet">Run <code>python -m agent strategy run</code> (part of the daily pipeline).</EmptyState>;
  }
  const areaName = o.areas.find((a) => a.key === area)?.name;
  return (
    <div className="space-y-5">
      <StatTiles
        stats={[
          { label: "Risks", value: o.kinds?.risk ?? 0, tone: "danger", sub: `${o.severity?.high ?? 0} items of high severity overall`, href: hrefWith("/strategy", cur, { kind: kind === "risk" ? undefined : "risk" }) },
          { label: "Opportunities", value: o.kinds?.opportunity ?? 0, tone: "success", href: hrefWith("/strategy", cur, { kind: kind === "opportunity" ? undefined : "opportunity" }) },
          { label: "Act on now", value: o.horizons?.now ?? 0, tone: "warning", sub: "horizon: the coming weeks", href: hrefWith("/strategy", cur, { horizon: horizon === "now" ? undefined : "now" }) },
          { label: "Verified cards read", value: o.run.cards_read, sub: `last ${o.run.window_days} days · run ${fmtDateTime(o.run.finished_at)} · ${fmtUsd(Number(o.run.cost_usd))}` },
        ]}
      />
      <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_22rem]">
        <div className="min-w-0 space-y-3">
          <div className="flex flex-wrap items-center gap-3">
            <PillTabs
              label="Kind"
              tabs={[undefined, ...KINDS].map((k) => ({
                href: hrefWith("/strategy", cur, { kind: k }), active: kind === k, label: k ? KIND[k].label : "All",
                count: k ? o.kinds?.[k] : o.items,
              }))}
            />
            <PillTabs
              label="Horizon"
              tabs={[undefined, ...HORIZONS].map((h) => ({
                href: hrefWith("/strategy", cur, { horizon: h }), active: horizon === h, label: h ? HORIZON[h] : "Any time", count: h ? o.horizons?.[h] : undefined,
              }))}
            />
          </div>
          {(areaName || department) && (
            <p className="text-sm">
              Filtered: {areaName && <strong>{areaName}</strong>} {department && <strong>{department}</strong>}{" "}
              <Link href={hrefWith("/strategy", cur, { area: undefined, department: undefined })} className="text-brand-strong hover:underline">clear</Link>
            </p>
          )}
          {items.data.items.length ? (
            <ul className="grid items-start gap-3 xl:grid-cols-2">
              {items.data.items.map((i) => <StrategyCard key={i.id} item={i} />)}
            </ul>
          ) : (
            <EmptyState icon={Target} title="Nothing matches these filters">Try another kind, horizon or area.</EmptyState>
          )}
        </div>
        <div className="space-y-4">
          <Panel title="Business impact" icon={Gauge} hint="Areas touched, by rule (inferred). Pick one to filter.">
            <ImpactMatrix areas={o.areas} active={area} />
          </Panel>
          <Panel title="Who could look into it" icon={BriefcaseBusiness} hint="Generic TSO functions (assumption, not Elia's org chart).">
            <ul className="space-y-1 text-sm">
              {Object.entries(o.departments ?? {}).map(([d, n]) => (
                <li key={d}>
                  <Link href={hrefWith("/strategy", cur, { department: department === d ? undefined : d })} aria-current={department === d ? "true" : undefined}
                        className={`flex items-baseline gap-2 rounded px-1.5 py-1 hover:bg-accent ${department === d ? "bg-accent font-semibold" : ""}`}>
                    <span className="flex-1">{d}</span>
                    <span className="text-xs text-muted-foreground tabular-nums">{n}</span>
                  </Link>
                </li>
              ))}
            </ul>
          </Panel>
          <Legend labels={o.labels} />
        </div>
      </div>
    </div>
  );
}

async function Briefing() {
  const r = await toResult(() => unwrap<StrategyBriefing>(api().GET("/strategy/briefing")));
  if (!r.ok) return <ErrorPanel title="Could not load the executive briefing" message={r.message} />;
  const b = r.data;
  if (!b.run || !b.headline) return <EmptyState icon={FileText} title="No briefing yet">{b.note}</EmptyState>;
  const h = b.headline;
  const pick = (title: string, list: StrategyBriefing["top_risks"], tone: "danger" | "success") => (
    <Panel title={title} icon={Target}>
      {list?.length ? (
        <ol className="space-y-3">
          {list.map((p, n) => (
            <li key={p.id} className="text-sm">
              <p className="font-semibold">
                {n + 1}. <Link href={`/strategy/${p.id}`} className="hover:text-primary hover:underline">{fixMojibake(p.title)}</Link>
              </p>
              <p className="mt-0.5 flex flex-wrap gap-1">
                <ToneBadge tone={LEVEL_TONE[p.severity]}>Severity {p.severity}</ToneBadge>
                <ToneBadge tone="neutral">{HORIZON[p.horizon]}</ToneBadge>
                <ToneBadge tone={tone}>{p.areas.slice(0, 3).join(" · ")}</ToneBadge>
              </p>
              <p className="mt-1 text-muted-foreground">{p.why ? stripCards(p.why) : fixMojibake(p.summary)}</p>
            </li>
          ))}
        </ol>
      ) : (
        <p className="text-sm text-muted-foreground">None in this run.</p>
      )}
    </Panel>
  );
  return (
    <article className="space-y-4">
      <p className="text-sm text-muted-foreground">
        Built by code from {b.generated_from}, run {fmtDateTime(b.run.finished_at)}. &ldquo;Why it may matter&rdquo; lines are checked model text (predictions); everything else is counted from verified cards.
      </p>
      <StatTiles
        stats={[
          { label: "Items", value: h.items, sub: `${h.high} high severity` },
          { label: "Risks", value: h.risks, tone: "danger", href: "/strategy?kind=risk" },
          { label: "Opportunities", value: h.opportunities, tone: "success", href: "/strategy?kind=opportunity" },
          { label: "High and now", value: h.act_now, tone: "warning", sub: "high severity, horizon weeks", href: "/strategy?horizon=now" },
        ]}
      />
      <div className="grid gap-4 lg:grid-cols-2">
        {pick("Top risks", b.top_risks, "danger")}
        {pick("Top opportunities", b.top_opportunities, "success")}
      </div>
      <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_20rem]">
        <Panel title="What each function could look into" icon={ListChecks} hint="Suggested checks from the top items (checked model text; generic functions).">
          <div className="space-y-3">
            {Object.entries(b.by_department ?? {}).map(([d, acts]) => (
              <section key={d}>
                <h3 className="text-sm font-semibold">{d}</h3>
                <ul className="mt-1 list-disc space-y-1 pl-5 text-sm">
                  {acts.slice(0, 4).map((a, i) => (
                    <li key={i}>
                      {stripCards(a.action)} <Link href={`/strategy/${a.item_id}`} className="text-xs text-brand-strong hover:underline">({fixMojibake(a.item).slice(0, 60)})</Link>
                    </li>
                  ))}
                </ul>
              </section>
            ))}
            {!Object.keys(b.by_department ?? {}).length && <p className="text-sm text-muted-foreground">No checked suggestions in this run.</p>}
          </div>
        </Panel>
        <div className="space-y-4">
          <Panel title="Busiest areas" icon={Gauge}>
            <ul className="space-y-1 text-sm">
              {b.areas?.map((a) => (
                <li key={a.name} className="flex justify-between"><span>{a.name}</span><span className="tabular-nums text-muted-foreground">{a.items}</span></li>
              ))}
            </ul>
          </Panel>
          {!!b.new_since_last_run?.length && (
            <Panel title="New since the last run" icon={Sparkles}>
              <ul className="space-y-1 text-sm">
                {b.new_since_last_run.map((n) => (
                  <li key={n.id}>
                    <ToneBadge tone={KIND[n.kind].tone}>{KIND[n.kind].label}</ToneBadge>{" "}
                    <Link href={`/strategy/${n.id}`} className="hover:underline">{fixMojibake(n.title)}</Link>
                  </li>
                ))}
              </ul>
            </Panel>
          )}
          <Panel title="Caveats" icon={Info}>
            <ul className="list-disc space-y-1 pl-4 text-xs text-muted-foreground">
              {b.caveats?.map((c) => <li key={c}>{c}</li>)}
            </ul>
          </Panel>
        </div>
      </div>
    </article>
  );
}
