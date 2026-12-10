import type { Metadata } from "next";
import Link from "next/link";
import { Building2, Grid3x3 } from "lucide-react";
import { api, can, getMe, toResult, unwrap } from "@/lib/api/server";
import type { CompanyRow, IntelCard, PositionGroup } from "@/lib/api/models";
import { AreaHeader } from "@/components/area/area-header";
import { StatTiles } from "@/components/area/stat-tiles";
import { CardsError, loadCards, MineToggle, WhatChanged } from "@/components/area/what-changed";
import { ErrorPanel } from "@/components/error-panel";
import { Panel } from "@/components/panel";
import { ToneBadge, type Tone } from "@/components/tone-badge";
import { areaByKey } from "@/lib/areas";
import { wikiHref } from "@/lib/wiki-links";
import { fmtDate } from "@/lib/format";

export const metadata: Metadata = { title: "Companies" };

const STANCE: Record<string, { label: string; tone: Tone }> = {
  supports: { label: "supports", tone: "success" },
  opposes: { label: "opposes", tone: "danger" },
  asks_for: { label: "asks for", tone: "info" },
  concerned: { label: "concerned", tone: "warning" },
  neutral: { label: "neutral", tone: "neutral" },
};
const KIND: Record<string, string> = { regulator: "Regulator", tso: "TSO", organisation: "Company" };
const companyHref = (c: IntelCard) => (c.ref?.["company_id"] != null ? wikiHref.entity(String(c.ref["company_id"])) : undefined);

export default async function CompaniesArea({ searchParams }: PageProps<"/areas/companies">) {
  const mine = (await searchParams).mine === "1";
  const area = areaByKey("companies");
  const [me, list, cards] = await Promise.all([
    getMe(),
    toResult(() => unwrap<CompanyRow[]>(api().GET("/companies"))),
    loadCards(area.categories, 200, mine),
  ]);
  const canAsk = can(me, "ask");
  if (!list.ok) return <ErrorPanel title="Could not load companies" message={list.message} />;
  const companies = list.data;

  // every company's positions by topic (one call each, in parallel)
  const pos = await Promise.all(
    companies.map(async (c) => {
      const r = await toResult(() =>
        unwrap<PositionGroup[]>(api().GET("/companies/{cid}/positions", { params: { path: { cid: c.id }, query: { group: "topic" } } })),
      );
      return { company: c, groups: r.ok ? r.data : [] };
    }),
  );
  const withPos = pos.filter((p) => p.groups.length);
  const topics = [...new Map(withPos.flatMap((p) => p.groups.map((g) => [g.topic_key, g.topic] as const))).entries()];
  const changed = withPos.flatMap((p) => p.groups.filter((g) => g.changed).map((g) => ({ company: p.company, g })));
  const statements = withPos.reduce((s, p) => s + p.groups.reduce((t, g) => t + g.count, 0), 0);
  const kinds = [...new Set(companies.map((c) => c.kind))];

  return (
    <div data-full>
      <AreaHeader canOpenAgents={can(me, "manage_users")} area={area} canAsk={canAsk} />
      <StatTiles
        stats={[
          { label: "Tracked organisations", value: companies.length, sub: kinds.map((k) => `${companies.filter((c) => c.kind === k).length} ${(KIND[k] ?? k).toLowerCase()}`).join(" · ") },
          { label: "With verified positions", value: withPos.length, sub: `${statements} statement${statements === 1 ? "" : "s"} in their own words` },
          { label: "Stance changes", value: changed.length, tone: changed.length ? "warning" : undefined, sub: changed[0] ? `${changed[0].company.name} on ${changed[0].g.topic}` : "none seen yet" },
          { label: "Verified facts", value: companies.reduce((s, c) => s + c.facts, 0), sub: "decisions, fines, publications" },
        ]}
      />
      <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_22rem]">
        <div className="min-w-0 space-y-4">
          <Panel title="Who said what, by topic" icon={Grid3x3} hint="The latest verified stance of each organisation per topic. Hover a cell for the statement; ⟳ means the stance changed over time.">
            {withPos.length ? (
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead>
                    <tr className="border-b text-xs text-muted-foreground">
                      <th className="py-2 pr-3 text-left font-medium">Organisation</th>
                      {topics.map(([k, name]) => (
                        <th key={k} className="px-2 py-2 text-left font-medium">
                          <Link href={wikiHref.topic(k)} className="hover:text-primary hover:underline">
                            {name}
                          </Link>
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody className="divide-y">
                    {withPos.map((p) => (
                      <tr key={p.company.id}>
                        <td className="py-2 pr-3">
                          <Link href={wikiHref.entity(p.company.id)} className="font-medium hover:text-primary hover:underline">
                            {p.company.name}
                          </Link>
                        </td>
                        {topics.map(([k]) => {
                          const g = p.groups.find((x) => x.topic_key === k);
                          if (!g) return <td key={k} className="px-2 py-2 text-muted-foreground/50">–</td>;
                          const s = STANCE[g.latest_stance] ?? { label: g.latest_stance, tone: "neutral" as Tone };
                          return (
                            <td key={k} className="px-2 py-2" title={g.positions[0]?.statement ?? undefined}>
                              <ToneBadge tone={s.tone}>
                                {s.label}
                                {g.changed && " ⟳"}
                              </ToneBadge>
                              <span className="ml-1 text-xs text-muted-foreground">{g.latest_at ? fmtDate(g.latest_at).slice(3) : ""}</span>
                            </td>
                          );
                        })}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <p className="text-sm text-muted-foreground">No verified positions yet. They appear once a company&apos;s own pages are approved as sources.</p>
            )}
          </Panel>
          <CardsError message={cards.error} />
          <WhatChanged toolbar={<MineToggle path="/areas/companies" params={{}} mine={mine} filter={cards.filter} />} cards={cards.cards} canAsk={canAsk} hrefOf={companyHref} title="Statements and proposals" hint="New positions and statements, each verified against the organisation's own words." />
        </div>
        <div className="min-w-0 space-y-4">
          <Panel title="All tracked organisations" icon={Building2} hint="Companies and public bodies only, never people.">
            <ul className="space-y-0.5">
              {companies.map((c) => (
                <li key={c.id}>
                  <Link href={wikiHref.entity(c.id)} className="flex items-baseline gap-2 rounded px-2 py-1.5 text-sm hover:bg-accent">
                    <span className="min-w-0 flex-1 truncate font-medium">{c.name}</span>
                    <span className="shrink-0 text-xs text-muted-foreground">{[KIND[c.kind] ?? c.kind, c.country].filter(Boolean).join(" · ")}</span>
                    <span className="w-14 shrink-0 text-right text-xs text-muted-foreground tabular-nums">{c.facts} facts</span>
                  </Link>
                </li>
              ))}
            </ul>
          </Panel>
        </div>
      </div>
    </div>
  );
}
