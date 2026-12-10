import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { Flag, LineChart, Table2 } from "lucide-react";
import { api, toResult, unwrap } from "@/lib/api/server";
import type { MarketStats, SearchResult } from "@/lib/api/models";
import { ErrorPanel } from "@/components/error-panel";
import { SeverityBadge } from "@/components/severity-badge";
import { ArticleHeader, ArticleLayout, Infobox, Muted, Section } from "@/components/wiki/article";
import { fmtNumber } from "@/lib/domain/overview";
import { fmtDate } from "@/lib/format";
import { DailyChart } from "./daily-chart";

export async function generateMetadata({ params }: PageProps<"/wiki/market/[key]">): Promise<Metadata> {
  return { title: `${decodeURIComponent((await params).key).replace(/_/g, " ")} · Market · Wiki` };
}

const n = (v: number | null | undefined) => (v == null ? "–" : fmtNumber(Number(v)));

export default async function MarketPage({ params }: PageProps<"/wiki/market/[key]">) {
  const key = decodeURIComponent((await params).key);
  // The series' description and provider come from /search: GET /markets reads every series' stats (slow).
  const [found, stats] = await Promise.all([
    toResult(() => unwrap<SearchResult>(api().GET("/search", { params: { query: { q: key.replace(/_/g, " "), types: "series", limit: 50 } } }))),
    toResult(() => unwrap<MarketStats>(api().GET("/markets/{series}/stats", { params: { path: { series: key }, query: { days: 60 } } }))),
  ]);
  if (!stats.ok && stats.status === 404) notFound();
  if (!stats.ok) return <ErrorPanel title="Could not load this market series" message={stats.message} />;
  const hit = found.ok ? found.data.groups.flatMap((g) => g.hits).find((h) => h.id === key) : undefined;
  const m = hit
    ? { provider: hit.meta?.split(" · ")[0] ?? null, description: hit.snippet?.replace(/\[\[|\]\]/g, "") || null }
    : undefined;
  const flagCount = (s0: MarketStats) => (s0.days ?? []).filter((d) => d.flags.length).length;
  const s = stats.data;
  const days = s.days ?? [];
  const flags = days.flatMap((d) => d.flags.map((f) => ({ ...f, day: d.day }))).concat(s.flags ?? []);
  const latest = days[0];

  return (
    <article>
      <ArticleHeader
        icon={LineChart}
        color="var(--kind-product)"
        title={s.name}
        subtitle={<>Market series · {m?.provider ?? "provider"}{s.unit && <> · {s.unit}</>}{s.frequency && <> · {s.frequency === "month" ? "monthly" : "quarter-hourly, summarised per day"}</>}</>}
        back={{ href: "/wiki?tab=markets", label: "Markets" }}
      />
      <ArticleLayout
        infobox={
          <Infobox
            title={s.name}
            items={[
              ["Key", <code key="k" className="text-xs">{s.key}</code>],
              ["Provider", m?.provider],
              ["Unit", s.unit],
              ["Status", s.status.replace(/_/g, " ")],
              ["Flagged days", s.days?.length ? `${flagCount(s)} of ${s.days.length}` : null],
            ]}
          />
        }
      >
        {m?.description && <p className="text-[0.95rem] leading-relaxed">{m.description}</p>}
        {s.status !== "active" && <Muted>Not collected yet: {s.status_note ?? s.status.replace(/_/g, " ")}.</Muted>}

        {latest && (
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            {[
              ["Latest day", fmtDate(latest.day)],
              ["Mean", `${n(latest.mean)}`],
              ["Min", `${n(latest.min)}`],
              ["Max", `${n(latest.max)}`],
            ].map(([k, v]) => (
              <div key={k} className="rounded-lg border bg-card p-3 shadow-xs">
                <p className="text-xs text-muted-foreground">{k}</p>
                <p className="mt-0.5 text-lg font-semibold tabular-nums">
                  {v}
                  {k !== "Latest day" && s.unit && <span className="ml-1 text-xs font-normal text-muted-foreground">{s.unit}</span>}
                </p>
              </div>
            ))}
          </div>
        )}

        {days.length > 1 && (
          <Section wide fit id="chart" title="Daily mean and range" icon={LineChart} hint={`Last ${days.length} days (UTC). The band is each day's minimum to maximum; ringed points are flagged days.`}>
            <div className="rounded-lg border bg-card p-3 shadow-xs">
              <DailyChart days={days} unit={s.unit} label={s.name} />
            </div>
          </Section>
        )}

        {flags.length > 0 && (
          <Section id="flags" title="Flagged days" icon={Flag} count={flags.length} hint="Anomalies and regime changes found by fixed rules. Context items happened the same day; that does not make them the cause.">
            <ul className="space-y-2 text-sm">
              {flags.map((f) => (
                <li key={f.id} className="flex items-start gap-2">
                  <SeverityBadge severity={f.severity} />
                  <span className="min-w-0 flex-1">
                    <span className="font-medium">{f.flag.replace(/_/g, " ")}</span>
                    {f.value != null && <span className="tabular-nums"> · {n(f.value)} {s.unit}</span>}
                    {f.reason && <span className="text-muted-foreground"> · {f.reason}</span>}
                  </span>
                  <span className="shrink-0 text-xs text-muted-foreground">{fmtDate(f.day)}</span>
                </li>
              ))}
            </ul>
          </Section>
        )}

        {days.length > 0 && (
          <Section wide id="table" title="Daily values" icon={Table2}>
            <div className="overflow-x-auto rounded-lg border bg-card shadow-xs">
              <table className="w-full text-sm tabular-nums">
                <thead className="border-b text-xs text-muted-foreground">
                  <tr>
                    {["Day", "Points", "Min", "Median", "Mean", "Max"].map((h) => (
                      <th key={h} className={h === "Day" ? "px-3 py-2 text-left font-medium" : "px-3 py-2 text-right font-medium"}>
                        {h}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody className="divide-y">
                  {days.map((d) => (
                    <tr key={d.day}>
                      <td className="px-3 py-1.5">
                        {fmtDate(d.day)}
                        {d.flags.length > 0 && <span className="ml-1 text-warning" title={d.flags.map((f) => f.flag).join(", ")}>⚑</span>}
                      </td>
                      <td className="px-3 py-1.5 text-right text-muted-foreground">{d.points}{!d.complete && " (partial)"}</td>
                      <td className="px-3 py-1.5 text-right">{n(d.min)}</td>
                      <td className="px-3 py-1.5 text-right">{n(d.p50)}</td>
                      <td className="px-3 py-1.5 text-right font-medium">{n(d.mean)}</td>
                      <td className="px-3 py-1.5 text-right">{n(d.max)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Section>
        )}

        {s.months && s.months.length > 0 && (
          <Section id="months" title="Monthly values" icon={Table2}>
            <ul className="divide-y rounded-lg border bg-card text-sm tabular-nums shadow-xs">
              {s.months.map((mo) => (
                <li key={mo.month} className="flex justify-between px-3 py-1.5">
                  <span>{fmtDate(mo.month)}</span>
                  <span>
                    {n(mo.value)} {s.unit}
                    {mo.change_pct != null && <span className="ml-2 text-xs text-muted-foreground">{mo.change_pct > 0 ? "+" : ""}{n(mo.change_pct)}%</span>}
                  </span>
                </li>
              ))}
            </ul>
          </Section>
        )}
        {s.note && <p className="text-xs text-muted-foreground">{s.note}</p>}
      </ArticleLayout>
    </article>
  );
}
