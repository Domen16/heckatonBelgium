import { Coins, Table2 } from "lucide-react";
import { api, toResult, unwrap } from "@/lib/api/server";
import type { CostsDaily } from "@/lib/api/models";
import { ErrorPanel } from "@/components/error-panel";
import { Panel } from "@/components/panel";
import { StatTiles } from "@/components/area/stat-tiles";
import { BarChart } from "@/components/area/bar-chart";
import { fmtShortDate, fmtUsd } from "@/lib/format";

/** What running the system costs per day: model spend by job against the daily budget, and collector volume. */
export async function CostsView() {
  const r = await toResult(() => unwrap<CostsDaily>(api().GET("/costs/daily", { params: { query: { days: 14 } } })));
  if (!r.ok) return <ErrorPanel title="Could not load costs" message={r.message} />;
  const { days, daily_budget_usd: budget } = r.data;
  const asc = [...days].sort((a, b) => a.day.localeCompare(b.day));
  const today = days[0];
  const total = days.reduce((s, d) => s + d.cost_usd, 0);
  const jobs = [...new Set(days.flatMap((d) => d.by_job.map((j) => j.job)))];
  const items = days.reduce((s, d) => s + (d.collector?.new_items ?? 0), 0);
  const share = today ? today.cost_usd / budget : 0;

  return (
    <>
      <StatTiles
        stats={[
          { label: "Model spend today", value: fmtUsd(today?.cost_usd ?? 0), tone: share > 0.9 ? "danger" : share > 0.7 ? "warning" : "success", sub: `${Math.round(share * 100)}% of the ${fmtUsd(budget)} daily budget` },
          { label: `Last ${days.length} days`, value: fmtUsd(total), sub: `about ${fmtUsd(total / Math.max(1, days.length))} a day` },
          { label: "Biggest job today", value: today?.by_job[0]?.job ?? "–", sub: today?.by_job[0] ? `${fmtUsd(today.by_job[0].cost_usd)} in ${today.by_job[0].calls} calls` : "" },
          { label: "Items collected", value: items.toLocaleString("en-GB"), sub: "collection costs $0 (no model)" },
        ]}
      />
      <div className="space-y-4">
        <Panel title="Model spend per day" icon={Coins} hint={`US dollars, UTC days. The daily budget is ${fmtUsd(budget)}; when it is used up, new AI work waits until tomorrow. ${r.data.note}`}>
          <BarChart
            color="var(--chart-2)"
            unit="USD"
            label={`Model spend per day over ${days.length} days; today ${fmtUsd(today?.cost_usd ?? 0)}. The table below has every value.`}
            bars={asc.map((d) => ({
              key: d.day,
              label: fmtShortDate(d.day),
              value: d.cost_usd,
              lines: [fmtUsd(d.cost_usd), ...d.by_job.slice(0, 4).map((j) => `${j.job}: ${fmtUsd(j.cost_usd)}`)],
            }))}
          />
        </Panel>
        <Panel title="By job" icon={Table2}>
          <div className="overflow-x-auto">
            <table className="w-full text-sm tabular-nums">
              <thead className="border-b text-xs text-muted-foreground">
                <tr>
                  <th className="py-2 pr-3 text-left font-medium">Day</th>
                  {jobs.map((j) => (
                    <th key={j} className="px-2 py-2 text-right font-medium">
                      {j}
                    </th>
                  ))}
                  <th className="px-2 py-2 text-right font-medium">Total</th>
                  <th className="px-2 py-2 text-right font-medium">Collector runs</th>
                  <th className="px-2 py-2 text-right font-medium">New items</th>
                </tr>
              </thead>
              <tbody className="divide-y">
                {days.map((d) => (
                  <tr key={d.day}>
                    <td className="py-1.5 pr-3">{fmtShortDate(d.day)}</td>
                    {jobs.map((j) => {
                      const x = d.by_job.find((b) => b.job === j);
                      return (
                        <td key={j} className="px-2 py-1.5 text-right text-muted-foreground">
                          {x ? fmtUsd(x.cost_usd) : "–"}
                        </td>
                      );
                    })}
                    <td className="px-2 py-1.5 text-right font-medium">{fmtUsd(d.cost_usd)}</td>
                    <td className="px-2 py-1.5 text-right text-muted-foreground">
                      {d.collector ? `${d.collector.ok} ok${d.collector.errors ? ` · ${d.collector.errors} errors` : ""}` : "–"}
                    </td>
                    <td className="px-2 py-1.5 text-right text-muted-foreground">{d.collector?.new_items ?? "–"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Panel>
      </div>
    </>
  );
}
