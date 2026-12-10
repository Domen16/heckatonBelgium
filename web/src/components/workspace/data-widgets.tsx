/**
 * Widgets on published numbers: metrics, data quality, anomalies with similar past events, cross-border comparison,
 * generation and consumption, outages. Every number comes from the API's deterministic calculations
 * (/workspace/metrics, /workspace/anomalies, /markets/compare, /grid-mix, /outages); nothing is estimated here.
 */
import Link from "next/link";
import { ChartColumnBig, Gauge, History, ShieldCheck, Sparkles, UtilityPole, Zap } from "lucide-react";
import { api, toResult, unwrap } from "@/lib/api/server";
import type { OutagesResponse } from "@/lib/api/models";
import type { Anomaly, MetricValue } from "@/lib/api/persona-models";
import { SeverityBadge } from "@/components/severity-badge";
import { ToneBadge } from "@/components/tone-badge";
import { askHref } from "@/lib/areas";
import { fmtDate, fmtDateTime, fmtShortDate } from "@/lib/format";
import { AVAILABILITY, FRESHNESS, fmtValue, numberParam, stringList } from "@/lib/domain/personas";
import { wikiHref } from "@/lib/wiki-links";
import { WidgetEmpty, WidgetError, WidgetFrame, type WidgetProps } from "./widget-shell";

async function loadMetrics(ids: string[]) {
  return toResult(() =>
    unwrap<{ metrics: MetricValue[] }>(api().GET("/workspace/metrics", { params: { query: { ids: ids.join(",") } } })),
  );
}

/** Latest value, the day's range and freshness per metric: one tile each. */
export async function MetricsWidget({ widget }: WidgetProps) {
  const ids = stringList(widget.params, "metrics");
  const r = await loadMetrics(ids);
  if (!r.ok) return <WidgetError widget={widget} icon={Gauge} message={r.message} />;
  return (
    <WidgetFrame widget={widget} icon={Gauge}>
      <ul className="grid grid-cols-2 gap-2.5 md:grid-cols-3 xl:grid-cols-4">
        {r.data.metrics.map((m) => {
          const f = m.freshness ? FRESHNESS[m.freshness.state] : null;
          const body = (
            <>
              <p className="line-clamp-2 min-h-8 text-xs text-muted-foreground">{m.label}</p>
              {m.availability !== "published" ? (
                <ToneBadge tone={AVAILABILITY[m.availability].tone} className="mt-1.5">{AVAILABILITY[m.availability].label}</ToneBadge>
              ) : (
                <p className="mt-1 text-xl font-semibold tracking-tight tabular-nums">
                  {fmtValue(m.value)} <span className="text-xs font-normal text-muted-foreground">{m.value !== null ? m.unit : ""}</span>
                </p>
              )}
              <p className="mt-0.5 text-[0.7rem] text-muted-foreground tabular-nums">
                {m.day ? `day ${fmtValue(m.day.min)} to ${fmtValue(m.day.max)}` : m.freshness?.text ?? m.note ?? ""}
              </p>
              <div className="mt-1.5 flex items-center gap-1.5 text-[0.7rem] text-muted-foreground">
                {f && <ToneBadge tone={f.tone}>{f.label}</ToneBadge>}
                {m.at && <span className="truncate">{fmtDateTime(m.at).slice(0, -4)}</span>}
              </div>
            </>
          );
          const cls = "block h-full rounded-md border bg-surface p-2.5";
          return (
            <li key={m.id} title={`${m.source}${m.freshness?.expected ? ` · ${m.freshness.expected}` : ""}`}>
              {m.series && m.availability === "published" ? (
                <Link href={wikiHref.series(m.series)} className={`${cls} transition-colors hover:border-primary/50 hover:bg-accent`}>{body}</Link>
              ) : (
                <div className={cls}>{body}</div>
              )}
            </li>
          );
        })}
      </ul>
    </WidgetFrame>
  );
}

/** How old each metric's latest point is, and whether its latest day is complete. */
export async function DataQualityWidget({ widget }: WidgetProps) {
  const r = await loadMetrics(stringList(widget.params, "metrics"));
  if (!r.ok) return <WidgetError widget={widget} icon={ShieldCheck} message={r.message} />;
  const rows = r.data.metrics;
  const bad = rows.filter((m) => m.freshness && m.freshness.state !== "fresh").length;
  return (
    <WidgetFrame widget={widget} icon={ShieldCheck} actions={<ToneBadge tone={bad ? "warning" : "success"}>{bad ? `${bad} need attention` : "All fresh"}</ToneBadge>}>
      <table className="w-full text-sm">
        <thead>
          <tr className="border-b text-left text-xs text-muted-foreground">
            <th scope="col" className="py-1.5 font-medium">Metric</th>
            <th scope="col" className="py-1.5 font-medium">Latest point (UTC)</th>
            <th scope="col" className="py-1.5 font-medium">State</th>
            <th scope="col" className="py-1.5 text-right font-medium">Points, latest day</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((m) => {
            const f = m.freshness ? FRESHNESS[m.freshness.state] : FRESHNESS.no_data;
            return (
              <tr key={m.id} className="border-b last:border-0">
                <td className="py-1.5 pr-2">{m.label}</td>
                <td className="py-1.5 pr-2 text-xs text-muted-foreground tabular-nums">{m.at ? fmtDateTime(m.at).slice(0, -4) : m.freshness?.text}</td>
                <td className="py-1.5 pr-2"><ToneBadge tone={f.tone}>{f.label}</ToneBadge></td>
                <td className="py-1.5 text-right text-xs tabular-nums">
                  {m.quality ? `${m.quality.points}${m.quality.complete_day ? " (complete)" : ""}` : "–"}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </WidgetFrame>
  );
}

const FLAG_WORDS: Record<string, string> = {
  high_anomaly: "unusually high", low_anomaly: "unusually low", volatile: "volatile", calm: "calm", long: "long (surplus)", short: "short (deficit)",
};

/** The Markets agent's flags, each with the closest earlier flags of the same kind (historical event similarity). */
export async function AnomaliesWidget({ widget, canAsk }: WidgetProps) {
  const series = stringList(widget.params, "series");
  const r = await toResult(() =>
    unwrap<{ anomalies: Anomaly[]; note: string }>(
      api().GET("/workspace/anomalies", {
        params: { query: { series: series.join(","), days: numberParam(widget.params, "days", 30), limit: numberParam(widget.params, "limit", 6) } },
      }),
    ),
  );
  if (!r.ok) return <WidgetError widget={widget} icon={History} message={r.message} />;
  const rows = r.data.anomalies;
  return (
    <WidgetFrame widget={widget} icon={History}>
      {!rows.length ? (
        <WidgetEmpty>No notable or major flags in this period.</WidgetEmpty>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="border-b text-xs text-muted-foreground">
              <tr>
                <th scope="col" className="py-1.5 pr-2 text-left font-medium">Day</th>
                <th scope="col" className="px-2 py-1.5 text-left font-medium">Flag</th>
                <th scope="col" className="px-2 py-1.5 text-left font-medium">Series</th>
                <th scope="col" className="px-2 py-1.5 text-right font-medium">Value</th>
                <th scope="col" className="px-2 py-1.5 text-left font-medium">Most similar before</th>
                <th scope="col" className="py-1.5 pl-2" />
              </tr>
            </thead>
            <tbody className="divide-y">
              {rows.map((a) => {
                const flag = FLAG_WORDS[a.flag] ?? a.flag;
                const prev = a.similar[0];
                const q = `Why was the ${a.name.toLowerCase()} ${flag} on ${fmtDate(a.day)}?${prev ? ` Compare it with ${fmtDate(prev.day)}.` : ""} Show the evidence.`;
                return (
                  <tr key={a.id} className="align-top">
                    <td className="py-2 pr-2 text-xs whitespace-nowrap tabular-nums">{fmtShortDate(a.day)}</td>
                    <td className="px-2 py-2">
                      <SeverityBadge severity={a.severity} />
                    </td>
                    <td className="px-2 py-2">
                      <Link href={wikiHref.series(a.series)} className="font-medium hover:text-primary hover:underline" title={`${a.name}: ${a.reason}`}>
                        {a.name.replace(/\s*\([^)]*\)\s*$/, "")}
                      </Link>{" "}
                      <span className="text-xs text-muted-foreground">{flag}</span>
                    </td>
                    <td className="px-2 py-2 text-right font-semibold whitespace-nowrap tabular-nums">
                      {a.value !== null ? `${fmtValue(a.value)} ${a.unit ?? ""}` : "–"}
                    </td>
                    <td className="px-2 py-2 text-xs whitespace-nowrap text-muted-foreground tabular-nums">
                      {prev ? (
                        <span title={prev.reason}>
                          {fmtShortDate(prev.day)} ({fmtValue(prev.value)}
                          {prev.value_gap_pct !== null ? `, ${fmtValue(prev.value_gap_pct)}% apart` : ""})
                        </span>
                      ) : (
                        "none kept"
                      )}
                    </td>
                    <td className="py-2 pl-2 text-right text-xs whitespace-nowrap">
                      {canAsk && (
                        <Link href={askHref(q)} className="inline-flex items-center gap-1 text-primary hover:underline">
                          <Sparkles className="size-3" aria-hidden /> Investigate
                        </Link>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
      <p className="mt-2 text-xs text-muted-foreground">Hover a series for the rule that flagged it. {r.data.note}</p>
    </WidgetFrame>
  );
}

interface CompareCell { mean: number | null; min: number | null; max: number | null; points: number; complete: boolean }
interface CompareResult {
  market: string; label: string; unit: string; note: string;
  countries: { country: string; series: string; status: string }[];
  days: { day: string; countries: Record<string, CompareCell>; be_minus_neighbours_mean: number | null }[];
}

/** Belgium against its neighbours, latest UTC day with data, one row per market (GET /markets/compare). */
export async function CompareWidget({ widget }: WidgetProps) {
  const markets = stringList(widget.params, "markets");
  const rs = await Promise.all(
    markets.map((m) => toResult(() => unwrap<CompareResult>(api().GET("/markets/compare", { params: { query: { market: m, days: 7 } } })))),
  );
  const ok = rs.flatMap((r) => (r.ok ? [r.data] : []));
  const failed = rs.find((r) => !r.ok);
  if (!ok.length && failed && !failed.ok) return <WidgetError widget={widget} icon={ChartColumnBig} message={failed.message} />;
  const countries = [...new Set(ok.flatMap((d) => d.countries.map((c) => c.country)))];
  return (
    <WidgetFrame widget={widget} icon={ChartColumnBig}>
      <div className="overflow-x-auto">
        <table className="w-full text-sm tabular-nums">
          <thead>
            <tr className="border-b text-xs text-muted-foreground">
              <th scope="col" className="py-1.5 pr-2 text-left font-medium">Market (daily mean)</th>
              {countries.map((c) => (
                <th key={c} scope="col" className="px-2 py-1.5 text-right font-medium">{c}</th>
              ))}
              <th scope="col" className="py-1.5 pl-2 text-right font-medium">BE minus neighbours</th>
            </tr>
          </thead>
          <tbody>
            {ok.map((d) => {
              const day = d.days.find((x) => Object.keys(x.countries).length > 1) ?? d.days[0];
              return (
                <tr key={d.market} className="border-b last:border-0">
                  <th scope="row" className="py-1.5 pr-2 text-left font-normal">
                    {d.label} <span className="text-xs text-muted-foreground">({d.unit}{day ? `, ${fmtShortDate(day.day)}` : ""})</span>
                  </th>
                  {countries.map((c) => {
                    const cell = day?.countries[c];
                    return (
                      <td key={c} className={`px-2 py-1.5 text-right ${c === "BE" ? "font-semibold" : ""}`} title={cell ? `min ${fmtValue(cell.min)}, max ${fmtValue(cell.max)}` : undefined}>
                        {cell ? fmtValue(cell.mean) : "–"}
                      </td>
                    );
                  })}
                  <td className="py-1.5 pl-2 text-right">{day?.be_minus_neighbours_mean != null ? fmtValue(day.be_minus_neighbours_mean) : "–"}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <p className="mt-2 text-xs text-muted-foreground">
        Published values only; a gap is a difference, not a cause.{" "}
        <Link href="/wiki?tab=compare" className="text-primary hover:underline">Day by day</Link>
      </p>
    </WidgetFrame>
  );
}

interface GridDay {
  day: string; load_mean_mw: number | null; load_peak_mw: number | null; load_peak_at: string | null; forecast_mape_pct: number | null;
  renewable_share_pct: number | null; low_carbon_share_pct: number | null; fossil_share_pct: number | null; complete: boolean;
  fuels: { fuel: string; name: string; mean_mw: number; share_pct: number | null }[];
}

/** Belgian load and generation mix of the latest UTC day (ENTSO-E, GET /grid-mix). */
export async function GridMixWidget({ widget }: WidgetProps) {
  const r = await toResult(() => unwrap<{ days: GridDay[]; note: string | null }>(api().GET("/grid-mix", { params: { query: { days: 2 } } })));
  if (!r.ok) return <WidgetError widget={widget} icon={Zap} message={r.message} />;
  const d = r.data.days.find((x) => x.complete) ?? r.data.days[0];
  if (!d) return <WidgetFrame widget={widget} icon={Zap}><WidgetEmpty>{r.data.note ?? "No data yet."}</WidgetEmpty></WidgetFrame>;
  const top = d.fuels.filter((f) => f.share_pct).slice(0, 6);
  return (
    <WidgetFrame widget={widget} icon={Zap} actions={<span className="text-xs text-muted-foreground">{fmtDate(d.day)}{d.complete ? "" : " (partial day)"}</span>}>
      <dl className="grid grid-cols-3 gap-2 text-sm">
        <div><dt className="text-xs text-muted-foreground">Mean load</dt><dd className="font-semibold tabular-nums">{fmtValue(d.load_mean_mw)} MW</dd></div>
        <div><dt className="text-xs text-muted-foreground">Peak</dt><dd className="font-semibold tabular-nums">{fmtValue(d.load_peak_mw)} MW</dd></div>
        <div><dt className="text-xs text-muted-foreground">Forecast error</dt><dd className="font-semibold tabular-nums">{fmtValue(d.forecast_mape_pct)}%</dd></div>
      </dl>
      <ul className="mt-3 space-y-1.5">
        {top.map((f) => (
          <li key={f.fuel} className="flex items-center gap-2 text-xs">
            <span className="w-24 shrink-0 truncate">{f.name}</span>
            <span className="h-2 flex-1 overflow-hidden rounded-full bg-muted">
              <span className="block h-full rounded-full bg-primary" style={{ width: `${Math.min(100, f.share_pct ?? 0)}%` }} />
            </span>
            <span className="w-12 text-right tabular-nums">{fmtValue(f.share_pct)}%</span>
          </li>
        ))}
      </ul>
      <p className="mt-2 text-xs text-muted-foreground">
        Low-carbon {fmtValue(d.low_carbon_share_pct)}% · renewable {fmtValue(d.renewable_share_pct)}% · fossil {fmtValue(d.fossil_share_pct)}% of generation. Source: ENTSO-E Transparency.
      </p>
    </WidgetFrame>
  );
}

/** Active outages from REMIT unavailability messages (GET /outages), one line per asset and period. */
export async function OutagesWidget({ widget }: WidgetProps) {
  const zone = typeof widget.params.zone === "string" ? widget.params.zone : "BE";
  const limit = numberParam(widget.params, "limit", 6);
  const r = await toResult(() => unwrap<OutagesResponse>(api().GET("/outages", { params: { query: { zone, active: true, limit: 60 } } })));
  if (!r.ok) return <WidgetError widget={widget} icon={UtilityPole} message={r.message} />;
  const seen = new Set<string>();
  const rows = r.data.outages
    .filter((o) => {
      const k = `${o.asset_name}|${o.starts_at}|${o.ends_at}|${o.planned}`;
      if (seen.has(k)) return false;
      seen.add(k);
      return true;
    })
    .sort((a, b) => Number(a.planned) - Number(b.planned) || (b.unavailable_mw ?? 0) - (a.unavailable_mw ?? 0));
  const forcedMw = rows.filter((o) => !o.planned).reduce((s, o) => s + (o.unavailable_mw ?? 0), 0);
  return (
    <WidgetFrame
      widget={widget}
      icon={UtilityPole}
      actions={<Link href="/areas/grid" className="text-xs text-primary hover:underline">All outages</Link>}
    >
      <p className="mb-2 text-xs text-muted-foreground">
        {rows.length} active in {zone} · {fmtValue(forcedMw)} MW unavailable from forced outages
      </p>
      {!rows.length ? (
        <WidgetEmpty>No active outages from approved sources.</WidgetEmpty>
      ) : (
        <ul className="divide-y text-sm">
          {rows.slice(0, limit).map((o) => (
            <li key={o.id} className="flex items-baseline gap-2 py-1.5">
              <ToneBadge tone={o.planned ? "info" : "danger"}>{o.planned ? "Planned" : "Forced"}</ToneBadge>
              <span className="min-w-0 flex-1 truncate" title={o.reason ?? undefined}>{o.asset_name}</span>
              <span className="shrink-0 text-xs tabular-nums">{o.unavailable_mw !== null ? `${fmtValue(o.unavailable_mw)} MW` : "grid element"}</span>
              <span className="w-20 shrink-0 text-right text-xs text-muted-foreground">{o.ends_at ? `to ${fmtShortDate(o.ends_at)}` : "open-ended"}</span>
            </li>
          ))}
        </ul>
      )}
    </WidgetFrame>
  );
}

