import type { Metadata } from "next";
import { requestNow } from "@/lib/clock";
import Link from "next/link";
import { Activity, ChartLine, Layers } from "lucide-react";
import { api, can, getMe, toResult, unwrap } from "@/lib/api/server";
import type { IntelCard, Shell } from "@/lib/api/models";
import { AreaHeader } from "@/components/area/area-header";
import { StatTiles } from "@/components/area/stat-tiles";
import { CardsError, loadCards, MineToggle, WhatChanged } from "@/components/area/what-changed";
import { Panel } from "@/components/panel";
import { Button } from "@/components/ui/button";
import { severityBar } from "@/components/severity-badge";
import { areaByKey } from "@/lib/areas";
import { groupByTheme, seriesFromCards } from "@/lib/domain/markets";
import { fmtNumber } from "@/lib/domain/overview";
import { wikiHref } from "@/lib/wiki-links";
import { fmtDateTime, fmtShortDate } from "@/lib/format";
import { cn } from "@/lib/utils";

export const metadata: Metadata = { title: "Markets" };

const DAY = 86_400_000;
const seriesHref = (c: IntelCard) => (typeof c.ref?.["series"] === "string" ? wikiHref.series(c.ref["series"] as string) : undefined);

export default async function MarketsArea({ searchParams }: PageProps<"/areas/markets">) {
  const mine = (await searchParams).mine === "1";
  const area = areaByKey("markets");
  const [me, cards, shell] = await Promise.all([getMe(), loadCards(area.categories, 200, mine), toResult(() => unwrap<Shell>(api().GET("/shell")))]);
  const canAsk = can(me, "ask");
  const now = requestNow();
  const recent = cards.cards.filter((c) => c.happened_at && now - Date.parse(c.happened_at) <= 7 * DAY);
  const major = recent.filter((c) => c.severity === "major");
  const notable = recent.filter((c) => c.severity === "notable");
  const series = seriesFromCards(cards.cards);
  const groups = groupByTheme(series);
  const tickers = shell.ok ? shell.data.tickers.items : [];
  const imb = tickers.find((t) => t.key === "imbalance_price");

  return (
    <div data-full>
      <AreaHeader canOpenAgents={can(me, "manage_users")} area={area} canAsk={canAsk} ask={major[0] ? `Why was there a ${major[0].title.toLowerCase()} on ${fmtShortDate(major[0].happened_at)}?` : undefined} />
      <StatTiles
        stats={[
          {
            label: "Imbalance price, latest ¼h",
            value: imb ? fmtNumber(imb.value) : "–",
            sub: imb ? `€/MWh at ${fmtDateTime(imb.at).slice(-9)}${imb.previous != null ? ` · was ${fmtNumber(imb.previous)}` : ""}` : "no data",
            href: "/overview",
          },
          { label: "Major flags, 7 days", value: major.length, tone: major.length ? "danger" : "success", sub: "extreme values against recent days" },
          { label: "Notable flags, 7 days", value: notable.length, tone: notable.length ? "warning" : undefined, sub: "unusual spreads and moves" },
          { label: "Series watched", value: series.length, sub: "BE, FR, NL, DE-LU and FCR" },
        ]}
      />
      <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_22rem]">
        <div className="min-w-0 space-y-4">
          <CardsError message={cards.error} />
          <WhatChanged
            toolbar={<MineToggle path="/areas/markets" params={{}} mine={mine} filter={cards.filter} />}
            cards={cards.cards}
            canAsk={canAsk}
            hrefOf={seriesHref}
            title="Unusual days"
            hint="Found by fixed rules against each series' own recent days. Same-day context is context, not a cause."
          />
          <Panel title="All series by theme" icon={Layers} hint="The dot is the most severe flag in the cards loaded; each row opens the series page with its chart.">
            <div className="grid gap-5 md:grid-cols-2">
              {groups.map((g) => (
                <section key={g.theme}>
                  <h3 className="mb-1 text-xs font-semibold tracking-wide text-muted-foreground uppercase">
                    {g.theme} ({g.rows.length})
                  </h3>
                  <ul>
                    {g.rows.map((r) => (
                      <li key={r.key}>
                        <Link href={wikiHref.series(r.key)} className="flex items-center gap-2 rounded px-1.5 py-1 text-sm hover:bg-accent">
                          <span className={cn("size-2 shrink-0 rounded-full", r.worst === "info" ? "bg-muted-foreground/30" : severityBar(r.worst))} aria-label={r.worst} />
                          <span className="min-w-0 flex-1 truncate">{r.name}</span>
                          {r.flagged > 0 && <span className="shrink-0 text-xs text-muted-foreground tabular-nums">{r.flagged} flag{r.flagged === 1 ? "" : "s"}</span>}
                        </Link>
                      </li>
                    ))}
                  </ul>
                </section>
              ))}
            </div>
          </Panel>
        </div>
        <div className="min-w-0 space-y-4">
          <Panel title="Live now" icon={Activity} hint="Elia, latest quarter-hour (UTC).">
            <ul className="space-y-2.5">
              {tickers.map((t) => {
                const d = t.previous != null ? t.value - t.previous : null;
                return (
                  <li key={t.key} className="flex items-baseline gap-2 text-sm">
                    <span className="min-w-0 flex-1 text-muted-foreground">{t.label}</span>
                    <span className="font-semibold tabular-nums">{fmtNumber(t.value)}</span>
                    <span className="w-14 text-xs text-muted-foreground">{t.unit}</span>
                    {d != null && <span className="w-16 text-right text-xs text-muted-foreground tabular-nums">{d > 0 ? "▲" : d < 0 ? "▼" : ""} {fmtNumber(Math.abs(d))}</span>}
                  </li>
                );
              })}
            </ul>
            <Button size="sm" variant="outline" asChild className="mt-3">
              <Link href="/overview">
                <ChartLine aria-hidden /> Price chart and alerts
              </Link>
            </Button>
          </Panel>
        </div>
      </div>
    </div>
  );
}
