import type { Metadata } from "next";
import Link from "next/link";
import { Cpu, ListFilter } from "lucide-react";
import { api, can, getMe, toResult, unwrap } from "@/lib/api/server";
import type { TechSignalsResponse, Technology } from "@/lib/api/models";
import { AreaHeader } from "@/components/area/area-header";
import { StatTiles } from "@/components/area/stat-tiles";
import { ErrorPanel } from "@/components/error-panel";
import { Panel } from "@/components/panel";
import { PillTabs, hrefWith } from "@/components/pill-tabs";
import { ToneBadge } from "@/components/tone-badge";
import { QuoteBlock } from "@/components/wiki/article";
import { areaByKey } from "@/lib/areas";
import { fixMojibake } from "@/lib/text";
import { wikiHref } from "@/lib/wiki-links";
import { fmtDate } from "@/lib/format";
import { fmtNumber } from "@/lib/domain/overview";
import { cn } from "@/lib/utils";

export const metadata: Metadata = { title: "Technology" };

const KINDS = ["capacity", "cost", "milestone", "policy", "innovation"] as const;
const str = (v: string | string[] | undefined) => (typeof v === "string" ? v : undefined);

export default async function TechnologyArea({ searchParams }: PageProps<"/areas/technology">) {
  const sp = await searchParams;
  const area = areaByKey("technology");
  const tech = str(sp.tech);
  const kind = KINDS.find((k) => k === sp.kind);
  const be = sp.region === "BE";
  const [me, techs, sig] = await Promise.all([
    getMe(),
    toResult(() => unwrap<Technology[]>(api().GET("/technology"))),
    toResult(() =>
      unwrap<TechSignalsResponse>(api().GET("/technology/signals", { params: { query: { tech, kind, region: be ? "BE" : undefined, limit: 100 } } })),
    ),
  ]);
  const canAsk = can(me, "ask");
  if (!techs.ok) return <ErrorPanel title="Could not load technologies" message={techs.message} />;
  const list = [...techs.data].sort((a, b) => b.signals - a.signals);
  const total = list.reduce((s, t) => s + t.signals, 0);
  const totalBe = list.reduce((s, t) => s + t.signals_be, 0);
  const cur = { tech, kind, region: be ? "BE" : undefined };
  const max = Math.max(1, ...list.map((t) => t.signals));
  const chosen = list.find((t) => t.key === tech);

  return (
    <div data-full>
      <AreaHeader canOpenAgents={can(me, "manage_users")} area={area} canAsk={canAsk} ask={chosen ? `What are the latest ${chosen.name.toLowerCase()} developments relevant to Belgium?` : undefined} />
      <StatTiles
        stats={[
          { label: "Technologies followed", value: list.length, sub: list.slice(0, 3).map((t) => t.name.split(" (")[0]).join(", ") },
          { label: "Verified signals", value: total, sub: "capacity, cost, milestones, policy" },
          { label: "About Belgium", value: totalBe, sub: "region set by code from the quote", href: hrefWith("/areas/technology", cur, { region: be ? undefined : "BE" }) },
          { label: "Most active", value: list[0]?.name.split(" (")[0] ?? "–", sub: list[0] ? `${list[0].signals} signals, ${list[0].documents} documents` : "" },
        ]}
      />
      <div className="grid gap-4 xl:grid-cols-[18rem_minmax(0,1fr)]">
        <Panel title="Technologies" icon={Cpu} hint="Bars: verified signals. Pick one to filter.">
          <ul className="space-y-1">
            {[{ key: undefined as string | undefined, name: "All technologies", signals: total, signals_be: totalBe }, ...list].map((t) => (
              <li key={t.key ?? "all"}>
                <Link
                  href={hrefWith("/areas/technology", cur, { tech: t.key })}
                  aria-current={t.key === tech ? "true" : undefined}
                  className={cn("block rounded px-2 py-1.5 text-sm hover:bg-accent", t.key === tech && "bg-accent font-semibold")}
                >
                  <span className="flex items-baseline gap-2">
                    <span className="min-w-0 flex-1 truncate">{t.name}</span>
                    <span className="text-xs text-muted-foreground tabular-nums">{t.signals}</span>
                  </span>
                  {t.key && (
                    <span className="mt-1 block h-1 overflow-hidden rounded-full bg-muted">
                      <span className="block h-full rounded-full" style={{ width: `${(t.signals / max) * 100}%`, background: area.color }} />
                    </span>
                  )}
                </Link>
              </li>
            ))}
          </ul>
        </Panel>
        <Panel title={chosen ? chosen.name : "Latest signals"} icon={ListFilter} hint={chosen?.description ?? "Newest first, Belgium first on the same day. Values and dates are copied from the quote."}>
          <PillTabs
            label="Kind of signal"
            className="mb-3"
            tabs={[
              { href: hrefWith("/areas/technology", cur, { kind: undefined }), label: "All kinds", active: !kind },
              ...KINDS.map((k) => ({ href: hrefWith("/areas/technology", cur, { kind: k }), label: k, active: kind === k })),
              { href: hrefWith("/areas/technology", cur, { region: be ? undefined : "BE" }), label: "Belgium only", active: be },
            ]}
          />
          {!sig.ok ? (
            <ErrorPanel message={sig.message} />
          ) : sig.data.signals.length ? (
            <ul className="grid items-start gap-3 lg:grid-cols-2 2xl:grid-cols-3">
              {sig.data.signals.map((s) => (
                <li key={s.id} className="rounded-lg border bg-card p-3 text-sm shadow-xs">
                  <div className="flex flex-wrap items-center gap-2">
                    <ToneBadge tone="info">{s.kind}</ToneBadge>
                    {s.value != null && (
                      <span className="font-semibold tabular-nums">
                        {fmtNumber(Number(s.value))} {s.unit}
                      </span>
                    )}
                    {s.regions.length > 0 && <span className="text-xs text-muted-foreground">{s.regions.join(", ")}</span>}
                    <span className="ml-auto text-xs text-muted-foreground">{s.technology}</span>
                  </div>
                  <p className="mt-1.5 font-medium">{fixMojibake(s.title)}</p>
                  <QuoteBlock>{fixMojibake(s.quote)}</QuoteBlock>
                  <p className="mt-1.5 text-xs text-muted-foreground">
                    <Link href={wikiHref.document(s.source_id)} className="hover:text-primary hover:underline">
                      {s.publisher}
                      {s.event_date ? ` · ${fmtDate(s.event_date)}` : ""}
                    </Link>
                  </p>
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-sm text-muted-foreground">No signal for this filter.</p>
          )}
        </Panel>
      </div>
    </div>
  );
}
