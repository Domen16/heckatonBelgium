import type { Metadata } from "next";
import Link from "next/link";
import { Globe2, Info, ListFilter } from "lucide-react";
import { api, can, getMe, toResult, unwrap } from "@/lib/api/server";
import type { GeoSignalsResponse, GeoTheme, Severity } from "@/lib/api/models";
import { AreaHeader } from "@/components/area/area-header";
import { StatTiles } from "@/components/area/stat-tiles";
import { ErrorPanel } from "@/components/error-panel";
import { Panel } from "@/components/panel";
import { PillTabs, hrefWith } from "@/components/pill-tabs";
import { ToneBadge, type Tone } from "@/components/tone-badge";
import { QuoteBlock } from "@/components/wiki/article";
import { areaByKey } from "@/lib/areas";
import { fixMojibake } from "@/lib/text";
import { wikiHref } from "@/lib/wiki-links";
import { fmtDate } from "@/lib/format";
import { fmtNumber } from "@/lib/domain/overview";
import { cn } from "@/lib/utils";

export const metadata: Metadata = { title: "Geopolitics" };

const KINDS = ["event", "measure", "agreement", "supply", "risk"] as const;
/** Countries a reader filters by most: Belgium, the EU, and the outside actors. */
const COUNTRIES = ["BE", "EU", "RU", "UA", "CN", "US", "NO", "MIDEAST"] as const;
const SEV_TONE: Record<Severity, Tone> = { major: "danger", notable: "warning", info: "neutral" };
/** A date only as precise as the quote wrote it: "2027", "Jan 2027" or the full day. Never invents a day. */
function fmtAsWritten(d: string, precision: "day" | "month" | "year" | null): string {
  if (precision === "year") return d.slice(0, 4);
  if (precision === "month")
    return new Date(`${d.slice(0, 7)}-01T00:00:00Z`).toLocaleDateString("en-GB", { month: "short", year: "numeric", timeZone: "UTC" });
  return fmtDate(d);
}
const str = (v: string | string[] | undefined) => (typeof v === "string" ? v : undefined);

export default async function GeopoliticsArea({ searchParams }: PageProps<"/areas/geopolitics">) {
  const sp = await searchParams;
  const area = areaByKey("geopolitics");
  const theme = str(sp.theme);
  const kind = KINDS.find((k) => k === sp.kind);
  const region = COUNTRIES.find((c) => c === sp.region);
  const [me, themes, sig] = await Promise.all([
    getMe(),
    toResult(() => unwrap<GeoTheme[]>(api().GET("/geopolitics"))),
    toResult(() =>
      unwrap<GeoSignalsResponse>(api().GET("/geopolitics/signals", { params: { query: { theme, kind, region, limit: 100 } } })),
    ),
  ]);
  const canAsk = can(me, "ask");
  if (!themes.ok) return <ErrorPanel title="Could not load geopolitical themes" message={themes.message} />;
  const list = [...themes.data].sort((a, b) => b.signals - a.signals);
  const total = list.reduce((s, t) => s + t.signals, 0);
  const totalBe = list.reduce((s, t) => s + t.signals_be, 0);
  const cur = { theme, kind, region };
  const max = Math.max(1, ...list.map((t) => t.signals));
  const chosen = list.find((t) => t.key === theme);
  const names = sig.ok ? sig.data.country_names : {};
  const notable = sig.ok ? sig.data.signals.filter((s) => s.severity && s.severity !== "info").length : 0;

  return (
    <div data-full>
      <AreaHeader canOpenAgents={can(me, "manage_users")}
        area={area}
        canAsk={canAsk}
        ask={chosen ? `How could recent ${chosen.name.toLowerCase()} developments affect Elia and the Belgian grid?` : undefined}
      />
      <StatTiles
        stats={[
          { label: "Themes followed", value: list.length, sub: list.slice(0, 3).map((t) => t.name).join(", ") },
          { label: "Verified signals", value: total, sub: "events, measures, agreements, supply, risks" },
          { label: "About Belgium", value: totalBe, sub: "country set by code from the quote", href: hrefWith("/areas/geopolitics", cur, { region: region === "BE" ? undefined : "BE" }) },
          { label: "Notable or major", value: notable, sub: chosen ? `in ${chosen.name}` : "in the list below (rule-based)" },
        ]}
      />
      <div className="grid gap-4 xl:grid-cols-[18rem_minmax(0,1fr)]">
        <Panel title="Themes" icon={Globe2} hint="Bars: verified signals. Pick one to filter.">
          <ul className="space-y-1">
            {[{ key: undefined as string | undefined, name: "All themes", signals: total }, ...list].map((t) => (
              <li key={t.key ?? "all"}>
                <Link
                  href={hrefWith("/areas/geopolitics", cur, { theme: t.key })}
                  aria-current={t.key === theme ? "true" : undefined}
                  className={cn("block rounded px-2 py-1.5 text-sm hover:bg-accent", t.key === theme && "bg-accent font-semibold")}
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
        <Panel
          title={chosen ? chosen.name : "Latest signals"}
          icon={ListFilter}
          hint={chosen?.description ?? "Newest first, Belgium first on the same day. Values and dates are copied from the quote."}
        >
          {chosen?.why && (
            <p className="mb-3 flex gap-2 rounded-md border border-dashed bg-muted/40 p-2.5 text-sm">
              <Info className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden />
              <span>
                <span className="font-medium">Why it matters to a TSO: </span>
                {chosen.why}
                <span className="block text-xs text-muted-foreground">A fixed note for this theme, not a reading of any one event.</span>
              </span>
            </p>
          )}
          <PillTabs
            label="Kind of signal"
            className="mb-2"
            tabs={[
              { href: hrefWith("/areas/geopolitics", cur, { kind: undefined }), label: "All kinds", active: !kind },
              ...KINDS.map((k) => ({ href: hrefWith("/areas/geopolitics", cur, { kind: k }), label: k, active: kind === k })),
            ]}
          />
          <PillTabs
            label="Country"
            className="mb-3"
            tabs={[
              { href: hrefWith("/areas/geopolitics", cur, { region: undefined }), label: "All countries", active: !region },
              ...COUNTRIES.map((c) => ({
                href: hrefWith("/areas/geopolitics", cur, { region: c }),
                label: names[c] ?? c,
                active: region === c,
              })),
            ]}
          />
          {!sig.ok ? (
            <ErrorPanel message={sig.message} />
          ) : sig.data.signals.length ? (
            <ul className="grid items-start gap-3 lg:grid-cols-2 2xl:grid-cols-3">
              {sig.data.signals.map((s) => (
                <li key={s.id} className="rounded-lg border bg-card p-3 text-sm shadow-xs">
                  <div className="flex flex-wrap items-center gap-2">
                    {s.severity && s.severity !== "info" && <ToneBadge tone={SEV_TONE[s.severity]}>{s.severity}</ToneBadge>}
                    <ToneBadge tone="info">{s.kind}</ToneBadge>
                    {s.value != null && (
                      <span className="font-semibold tabular-nums">
                        {fmtNumber(Number(s.value))} {s.unit}
                      </span>
                    )}
                    {s.regions.length > 0 && (
                      <span className="text-xs text-muted-foreground">{s.regions.map((r) => names[r] ?? r).join(", ")}</span>
                    )}
                    {!chosen && <span className="ml-auto text-xs text-muted-foreground">{s.theme}</span>}
                  </div>
                  <p className="mt-1.5 font-medium">{fixMojibake(s.title)}</p>
                  <QuoteBlock>{fixMojibake(s.quote)}</QuoteBlock>
                  <p className="mt-1.5 text-xs text-muted-foreground">
                    <Link href={wikiHref.document(s.source_id)} className="hover:text-primary hover:underline">
                      {s.publisher}
                      {s.published_at ? ` · ${fmtDate(s.published_at)}` : ""}
                      {s.event_date ? ` · about ${fmtAsWritten(s.event_date, s.date_precision)}` : ""}
                    </Link>
                  </p>
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-sm text-muted-foreground">No signal for this filter.</p>
          )}
          {sig.ok && <p className="mt-3 text-xs text-muted-foreground">{sig.data.note}</p>}
        </Panel>
      </div>
    </div>
  );
}
