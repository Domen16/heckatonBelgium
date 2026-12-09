import { Suspense } from "react";
import { AreaStrip, AreaStripSkeleton } from "@/components/area/area-strip";
import { OfficialLatest, OfficialLatestSkeleton } from "@/components/official/official-latest";
import type { Metadata } from "next";
import { Info } from "lucide-react";
import { api, toResult, unwrap } from "@/lib/api/server";
import type { ChangePanel, Overview, OverviewRange } from "@/lib/api/models";
import { ErrorPanel } from "@/components/error-panel";
import { hrefWith } from "@/components/pill-tabs";
import { OverviewToolbar } from "./overview-toolbar";
import { KpiCards } from "./kpi-cards";
import { PriceChart } from "./price-chart";
import { RecentAlerts } from "./recent-alerts";
import { KeyTakeaways } from "./key-takeaways";
import { AlertPanel } from "./alert-panel";

export const metadata: Metadata = { title: "Market overview" };

const RANGES: OverviewRange[] = ["24h", "7d", "30d", "90d"];
const RANGE_LABEL: Record<OverviewRange, string> = { "24h": "24h", "7d": "7 days", "30d": "30 days", "90d": "90 days" };
const DAY = /^\d{4}-\d{2}-\d{2}$/;

export default async function OverviewPage({ searchParams }: PageProps<"/overview">) {
  const sp = await searchParams;
  const range = RANGES.find((r) => r === sp.range) ?? "24h";
  const day = typeof sp.day === "string" && DAY.test(sp.day) ? sp.day : null;
  const r = await toResult(() =>
    unwrap<Overview>(api().GET("/overview", { params: { query: { range, day: day ?? undefined } } })),
  );
  if (!r.ok) return <ErrorPanel title="Could not load the market overview" message={r.message} />;
  const o = r.data;

  // ?alert=0 closes the panel; no ?alert opens the most important alert of the window
  const alertParam = typeof sp.alert === "string" ? Number(sp.alert) : NaN;
  const alertId = sp.alert === "0" ? null : Number.isInteger(alertParam) && alertParam > 0 ? alertParam : o.default_alert;
  const panel = alertId
    ? await toResult(() => unwrap<ChangePanel>(api().GET("/changes/{cid}/panel", { params: { path: { cid: alertId } } })))
    : null;

  const current = { range: range === "24h" ? undefined : range, day: day ?? undefined };
  const alertHref = hrefWith("/overview", current, { alert: "{id}" }).replace("%7Bid%7D", "{id}");
  const closeHref = hrefWith("/overview", current, { alert: "0" });
  const rangeHrefs = Object.fromEntries(
    RANGES.map((x) => [x, hrefWith("/overview", { ...current, alert: sp.alert as string | undefined }, { range: x === "24h" ? undefined : x, day: undefined })]),
  ) as Record<OverviewRange, string>;
  const dayHref = hrefWith("/overview", {}, { day: "{day}" }).replace("%7Bday%7D", "{day}");

  const asOf = o.as_of ? new Date(o.as_of) : null;
  const fmtShort = (d: Date) =>
    d.toLocaleString("en-GB", { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit", timeZone: "UTC" }) + " UTC";
  const windowLabel = day
    ? new Date(day).toLocaleDateString("en-GB", { day: "2-digit", month: "short", timeZone: "UTC" })
    : RANGE_LABEL[range];
  const selected = panel?.ok ? panel.data.id : null;

  return (
    <div data-full className="grid items-start gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(22rem,27rem)]">
      <div className={panel ? "space-y-4" : "space-y-4 lg:col-span-2"}>
        <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
          <div>
            <h1 className="font-heading text-2xl font-bold tracking-tight">Market overview</h1>
            <p className="text-sm text-muted-foreground">Energy market intelligence for {o.region}, from approved sources only.</p>
          </div>
          <OverviewToolbar
            range={range}
            day={day}
            hrefs={rangeHrefs}
            dayHref={dayHref}
            asOfLabel={asOf ? fmtShort(asOf) : null}
            fresh={o.fresh}
            maxDay={o.as_of?.slice(0, 10)}
          />
        </div>

        <KpiCards k={o.kpis} windowLabel={windowLabel} previousLabel={day ? "the day before" : `the previous ${RANGE_LABEL[range]}`} />

        {/* every area at a glance; streams in, so it never slows the market numbers above */}
        <Suspense fallback={<AreaStripSkeleton />}>
          <AreaStrip />
        </Suspense>

        {/* the mentors' official sources: newsletters and press releases, high on the first screen */}
        <Suspense fallback={<OfficialLatestSkeleton />}>
          <OfficialLatest />
        </Suspense>

        <section className="rounded-xl border bg-card p-4 shadow-xs">
          <div className="mb-2 flex flex-wrap items-center gap-x-4 gap-y-1">
            <h2 className="flex items-center gap-2 font-semibold">
              Imbalance price <span className="font-normal text-muted-foreground">— {o.region}</span>
              <span title="Elia's imbalance price per quarter-hour (latest published value). Shaded: periods the change detector flagged; click one to open it.">
                <Info className="size-4 text-muted-foreground" aria-hidden />
              </span>
            </h2>
            <div className="ml-auto flex items-center gap-4 text-xs text-muted-foreground" aria-hidden>
              <span className="flex items-center gap-1.5">
                <span className="h-0.5 w-5 rounded bg-chart-1" /> Imbalance price (€/MWh)
              </span>
              <span className="flex items-center gap-1.5">
                <span className="w-5 border-t-2 border-dashed border-muted-foreground" /> {o.threshold} €/MWh (major threshold)
              </span>
            </div>
          </div>
          <PriceChart data={o} selected={selected} alertHref={alertHref} />
        </section>

        <div className="grid gap-4 xl:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
          <RecentAlerts alerts={o.recent} selected={selected} alertHref={alertHref} />
          <KeyTakeaways items={o.takeaways} label={windowLabel} alertHref={alertHref} />
        </div>
      </div>

      {panel &&
        (panel.ok ? (
          <AlertPanel key={panel.data.id} c={panel.data} closeHref={closeHref} alertHref={alertHref} region={o.region} />
        ) : (
          <ErrorPanel title="Could not load this alert" message={panel.message} />
        ))}
    </div>
  );
}
