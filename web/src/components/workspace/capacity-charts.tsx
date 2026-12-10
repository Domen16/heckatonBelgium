"use client";

import { TimeChart, type TimeSeries } from "@/components/charts/time-chart";
import type { CapacityDay } from "@/lib/api/meeting-models";

const DAY_MS = 86_400_000;
/** a Brussels day as the chart's x value (local midnight) */
const at = (day: string) => Date.parse(`${day}T00:00:00+01:00`);

function series(days: CapacityDay[], defs: [keyof CapacityDay, string][]): TimeSeries[] {
  return defs.map(([k, label]) => ({
    key: String(k),
    label,
    t: days.map((d) => at(d.day)),
    v: days.map((d) => (typeof d[k] === "number" ? (d[k] as number) : null)),
  }));
}

/** Two charts, one unit each (no dual axis): the daily cost of covering the upward need, and the average awarded price. */
export function CapacityCharts({ days }: { days: CapacityDay[] }) {
  return (
    <div className="grid gap-4 xl:grid-cols-2">
      <figure>
        <figcaption className="mb-1 text-xs font-medium text-muted-foreground">
          Daily cost of the upward aFRR + mFRR need, EUR: two auctions vs one joint auction (what-if estimate)
        </figcaption>
        <TimeChart
          series={series(days, [
            ["separate_est", "Two separate auctions"],
            ["joint_est", "One joint auction (estimate)"],
          ])}
          unit="EUR"
          decimals={0}
          gapMs={2 * DAY_MS}
          height={200}
        />
      </figure>
      <figure>
        <figcaption className="mb-1 text-xs font-medium text-muted-foreground">Average awarded capacity price per day, upward, EUR/MW/h</figcaption>
        <TimeChart
          series={series(days, [
            ["afrr_price", "aFRR"],
            ["mfrr_price", "mFRR"],
          ])}
          unit="EUR/MW/h"
          decimals={2}
          gapMs={2 * DAY_MS}
          height={200}
        />
      </figure>
    </div>
  );
}
