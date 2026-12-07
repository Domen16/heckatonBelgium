import { describe, expect, it } from "vitest";
import type { Outage } from "@/lib/api/models";
import { dailyUnavailable, filterOutages, summarise } from "./outages";

const NOW = Date.parse("2026-12-07T10:00:00Z");
let id = 0;
const o = (starts: string, ends: string | null, extra: Partial<Outage> = {}): Outage => ({
  id: ++id, feed: "elia_generation", version: 1, versions: 1, state: "active", publisher: "Elia", asset_name: `Unit ${id}`,
  asset_type: "generation", company_id: null, company_name: null, fuel: "Gas", bidding_zone: "BE", border: null,
  installed_mw: 400, unavailable_mw: 400, available_mw: 0, starts_at: starts, ends_at: ends, planned: true, reason: null,
  url: null, published_at: null, ...extra,
});

const all = [
  o("2026-12-01T00:00:00Z", "2026-12-10T00:00:00Z"), // active, planned
  o("2026-12-06T00:00:00Z", null, { planned: false, unavailable_mw: 158, fuel: "Water" }), // active, forced, open end
  o("2026-12-09T00:00:00Z", "2026-12-12T00:00:00Z", { unavailable_mw: 100 }), // upcoming
  o("2026-12-02T00:00:00Z", "2026-12-20T00:00:00Z", { state: "cancelled" }), // cancelled: never counts
  o("2026-11-01T00:00:00Z", "2026-11-05T00:00:00Z"), // over
];

describe("outages", () => {
  it("summarises what is out now", () => {
    const s = summarise(all, NOW);
    expect([s.activeCount, s.activeMw, s.forcedCount, s.forcedMw, s.upcomingCount, s.upcomingMw]).toEqual([2, 558, 1, 158, 1, 100]);
    expect(s.byFuel.map((f) => f.fuel)).toEqual(["Gas", "Water"]);
  });
  it("filters views", () => {
    expect(filterOutages(all, "active", NOW).map((x) => x.unavailable_mw)).toEqual([400, 158]);
    expect(filterOutages(all, "upcoming", NOW)).toHaveLength(1);
    expect(filterOutages(all, "forced", NOW)).toHaveLength(1);
    expect(filterOutages(all, "all", NOW)).toHaveLength(5);
  });
  it("adds up MW per day at noon UTC", () => {
    const d = dailyUnavailable(all, NOW, 6);
    expect(d.map((x) => x.mw)).toEqual([558, 558, 658, 258, 258, 158]);
    expect(d[0]).toMatchObject({ day: "2026-12-07", count: 2, forced: 1 });
  });
});
