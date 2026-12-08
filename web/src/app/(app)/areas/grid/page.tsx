import type { Metadata } from "next";
import { requestNow } from "@/lib/clock";
import { CalendarClock, ExternalLink, Gauge, ListFilter, Zap } from "lucide-react";
import { api, can, getMe, toResult, unwrap } from "@/lib/api/server";
import type { Outage, OutagesResponse } from "@/lib/api/models";
import { AreaHeader } from "@/components/area/area-header";
import { StatTiles } from "@/components/area/stat-tiles";
import { BarChart } from "@/components/area/bar-chart";
import { CardsError, loadCards, MineToggle, WhatChanged } from "@/components/area/what-changed";
import { ErrorPanel } from "@/components/error-panel";
import { Panel } from "@/components/panel";
import { PillTabs, hrefWith } from "@/components/pill-tabs";
import { ToneBadge } from "@/components/tone-badge";
import { areaByKey } from "@/lib/areas";
import { dailyUnavailable, filterOutages, mw, summarise, type OutageView } from "@/lib/domain/outages";
import { fmtNumber } from "@/lib/domain/overview";
import { fmtDate, fmtDateTime, fmtShortDate } from "@/lib/format";
import { safeHttpUrl } from "@/lib/url";

export const metadata: Metadata = { title: "Grid & outages" };

const VIEWS: { key: OutageView; label: string }[] = [
  { key: "active", label: "Out now" },
  { key: "upcoming", label: "Next 30 days" },
  { key: "forced", label: "Forced" },
  { key: "all", label: "All messages" },
];
const str = (v: string | string[] | undefined) => (typeof v === "string" ? v : undefined);
const MW = (n: number) => `${fmtNumber(n, 0)} MW`;
/** grid elements (lines, transformers) carry no MW in Elia's messages: say what they are instead of "0 MW" */
const mwLabel = (o: Outage) => (o.asset_type === "transmission" && !mw(o) ? "grid element" : MW(mw(o)));

export default async function GridArea({ searchParams }: PageProps<"/areas/grid">) {
  const sp = await searchParams;
  const view = VIEWS.find((v) => v.key === sp.view)?.key ?? "active";
  const mine = sp.mine === "1";
  const type = ["generation", "transmission"].includes(str(sp.type) ?? "") ? str(sp.type) : undefined;
  const area = areaByKey("grid");
  const [me, r, changes] = await Promise.all([
    getMe(),
    toResult(() => unwrap<OutagesResponse>(api().GET("/outages", { params: { query: { limit: 500 } } }))),
    loadCards(["infrastructure"], 200, mine),
  ]);
  const canAsk = can(me, "ask");
  if (!r.ok) return <ErrorPanel title="Could not load outages" message={r.message} />;

  const all = r.data.outages;
  const now = requestNow();
  const s = summarise(all, now);
  const days = dailyUnavailable(all, now, 30);
  const rows = filterOutages(all, view, now, type);
  const waiting = r.data.feeds.filter((f) => f.status !== "active");
  const cur = { view: view === "active" ? undefined : view, type, mine: mine ? "1" : undefined };

  return (
    <>
      <AreaHeader canOpenAgents={can(me, "manage_users")} area={area} canAsk={canAsk} />
      <StatTiles
        stats={[
          { label: "Unavailable now", value: MW(s.activeMw), sub: `${s.activeCount} units and grid elements`, href: "/areas/grid" },
          { label: "Forced outages", value: s.forcedCount, sub: `${MW(s.forcedMw)} out unplanned`, tone: s.forcedCount ? "danger" : "success", href: "/areas/grid?view=forced" },
          { label: "Starting in 30 days", value: s.upcomingCount, sub: `${MW(s.upcomingMw)} planned`, href: "/areas/grid?view=upcoming" },
          { label: "Largest share now", value: s.byFuel[0]?.fuel ?? "–", sub: s.byFuel[0] ? `${MW(s.byFuel[0].mw)} in ${s.byFuel[0].count} units` : "nothing out" },
        ]}
      />

      <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_24rem]">
        <div className="min-w-0 space-y-4">
          <Panel title="Capacity unavailable, next 30 days" icon={Gauge} hint="Sum of announced unavailable MW at 12:00 UTC each day (Belgium, Elia). Cancelled messages are left out.">
            <BarChart
              color={area.color}
              unit="MW"
              label={`Unavailable capacity per day for the next 30 days, from ${MW(days[0].mw)} today. The list below has every outage.`}
              bars={days.map((d) => ({
                key: d.day,
                label: fmtShortDate(d.day),
                value: d.mw,
                lines: [`${d.count} outages`, d.forced ? `${d.forced} forced` : "all planned"],
              }))}
            />
            {s.byFuel.length > 0 && (
              <p className="mt-2 text-xs text-muted-foreground">
                Out now by fuel: {s.byFuel.filter((f) => f.mw > 0).slice(0, 6).map((f) => `${f.fuel} ${MW(f.mw)}`).join(" · ")}
              </p>
            )}
          </Panel>

          <Panel
            title="Outages"
            icon={ListFilter}
            hint={`${rows.length} shown. Latest version of each Elia message; MW, dates and planned/forced are Elia's own fields.`}
          >
            <PillTabs
              label="Which outages"
              className="mb-2"
              tabs={VIEWS.map((v) => ({ href: hrefWith("/areas/grid", cur, { view: v.key === "active" ? undefined : v.key }), label: v.label, active: v.key === view }))}
            />
            <PillTabs
              label="Asset type"
              className="mb-3"
              tabs={[
                { href: hrefWith("/areas/grid", cur, { type: undefined }), label: "Everything", active: !type },
                { href: hrefWith("/areas/grid", cur, { type: "generation" }), label: "Generation", active: type === "generation" },
                { href: hrefWith("/areas/grid", cur, { type: "transmission" }), label: "Grid elements", active: type === "transmission" },
              ]}
            />
            <OutageList rows={rows.slice(0, 80)} />
            {rows.length > 80 && <p className="mt-2 text-xs text-muted-foreground">First 80 of {rows.length}, largest or soonest first.</p>}
          </Panel>
        </div>

        <div className="min-w-0 space-y-4">
          <Panel title="Coming up" icon={CalendarClock} hint="The next planned outages to start.">
            <ul className="space-y-2 text-sm">
              {filterOutages(all, "upcoming", now)
                .slice(0, 8)
                .map((o) => (
                  <li key={o.id} className="flex items-baseline gap-2">
                    <span className="w-14 shrink-0 text-xs text-muted-foreground tabular-nums">{fmtShortDate(o.starts_at)}</span>
                    <span className="min-w-0 flex-1 truncate">{o.asset_name}</span>
                    <span className="shrink-0 text-xs text-muted-foreground tabular-nums">{mwLabel(o)}</span>
                  </li>
                ))}
              {!s.upcomingCount && <li className="text-muted-foreground">Nothing planned to start in the next 30 days.</li>}
            </ul>
          </Panel>
          <CardsError message={changes.error} />
          <WhatChanged toolbar={<MineToggle path="/areas/grid" params={cur} mine={mine} filter={changes.filter} />} cards={changes.cards} canAsk={canAsk} title="Tenders and grid works" hint="Procurement notices (TED) for substations, lines and cables, open tenders first." max={5} />
          {waiting.length > 0 && (
            <Panel title="Coverage" icon={Zap}>
              <p className="text-xs text-muted-foreground">
                Belgium comes from Elia. Waiting: {waiting.map((f) => `${f.name} (${f.status.replace(/_/g, " ")})`).join(", ")}.
              </p>
            </Panel>
          )}
        </div>
      </div>
    </>
  );
}

function OutageList({ rows }: { rows: Outage[] }) {
  if (!rows.length) return <p className="text-sm text-muted-foreground">No outage in this view.</p>;
  return (
    <ul className="divide-y rounded-md border">
      {rows.map((o) => {
        const href = safeHttpUrl(o.url);
        const share = o.installed_mw ? Math.min(1, mw(o) / Number(o.installed_mw)) : null;
        return (
          <li key={o.id} className="px-3 py-2.5 text-sm">
            <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
              <span className="font-medium">{o.asset_name}</span>
              <ToneBadge tone={o.planned ? "neutral" : "danger"}>{o.planned ? "planned" : "forced"}</ToneBadge>
              {o.state === "cancelled" && <ToneBadge tone="neutral">cancelled</ToneBadge>}
              <span className="text-xs text-muted-foreground">
                {[o.fuel, o.asset_type === "transmission" ? "grid element" : null, o.reason].filter(Boolean).join(" · ")}
              </span>
              <span className="ml-auto font-semibold tabular-nums">{mwLabel(o)}</span>
            </div>
            <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted-foreground">
              <span>
                {fmtDateTime(o.starts_at)} → {o.ends_at ? fmtDateTime(o.ends_at) : "open end"}
              </span>
              {share != null && (
                <span className="inline-flex items-center gap-1.5" title={`${Math.round(share * 100)}% of ${MW(Number(o.installed_mw))} installed`}>
                  <span className="inline-block h-1.5 w-16 overflow-hidden rounded-full bg-muted">
                    <span className="block h-full rounded-full bg-foreground/60" style={{ width: `${share * 100}%` }} />
                  </span>
                  {Math.round(share * 100)}% of {MW(Number(o.installed_mw))}
                </span>
              )}
              <span>
                version {o.version}
                {o.published_at && <> · published {fmtDate(o.published_at)}</>}
              </span>
              {href && (
                <a href={href} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 hover:text-primary">
                  Elia message <ExternalLink className="size-3" aria-hidden />
                </a>
              )}
            </div>
          </li>
        );
      })}
    </ul>
  );
}
