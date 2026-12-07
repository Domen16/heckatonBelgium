/** Outage arithmetic for the Grid & outages screen. Pure, so it is tested. Times are UTC. */
import type { Outage } from "@/lib/api/models";

const DAY = 86_400_000;
const t = (s: string) => Date.parse(s);

export function isLive(o: Outage): boolean {
  return o.state !== "cancelled";
}

/** Unavailable at instant `at`. */
export function activeAt(o: Outage, at: number): boolean {
  return isLive(o) && t(o.starts_at) <= at && (o.ends_at == null || t(o.ends_at) > at);
}

export function mw(o: Outage): number {
  return Number(o.unavailable_mw ?? 0);
}

export type OutageView = "active" | "upcoming" | "forced" | "all";

export function filterOutages(all: Outage[], view: OutageView, now: number, type?: string): Outage[] {
  const horizon = now + 30 * DAY;
  return all
    .filter((o) => !type || o.asset_type === type)
    .filter((o) => {
      if (view === "active") return activeAt(o, now);
      if (view === "upcoming") return isLive(o) && t(o.starts_at) > now && t(o.starts_at) <= horizon;
      if (view === "forced") return isLive(o) && !o.planned && (o.ends_at == null || t(o.ends_at) > now);
      return true;
    })
    .sort((a, b) =>
      view === "active" || view === "forced" ? mw(b) - mw(a) : view === "upcoming" ? t(a.starts_at) - t(b.starts_at) : t(b.starts_at) - t(a.starts_at),
    );
}

export interface OutageSummary {
  activeCount: number;
  activeMw: number;
  forcedCount: number;
  forcedMw: number;
  upcomingCount: number;
  upcomingMw: number;
  /** active MW by fuel (or asset type), biggest first */
  byFuel: { fuel: string; mw: number; count: number }[];
}

export function summarise(all: Outage[], now: number): OutageSummary {
  const active = all.filter((o) => activeAt(o, now));
  const forced = active.filter((o) => !o.planned);
  const upcoming = filterOutages(all, "upcoming", now);
  const fuels = new Map<string, { mw: number; count: number }>();
  for (const o of active) {
    const k = o.fuel ?? (o.asset_type === "transmission" ? "Grid element" : "Other");
    const f = fuels.get(k) ?? { mw: 0, count: 0 };
    f.mw += mw(o);
    f.count += 1;
    fuels.set(k, f);
  }
  const sum = (xs: Outage[]) => xs.reduce((s, o) => s + mw(o), 0);
  return {
    activeCount: active.length,
    activeMw: sum(active),
    forcedCount: forced.length,
    forcedMw: sum(forced),
    upcomingCount: upcoming.length,
    upcomingMw: sum(upcoming),
    byFuel: [...fuels].map(([fuel, v]) => ({ fuel, ...v })).sort((a, b) => b.mw - a.mw),
  };
}

/** MW unavailable at 12:00 UTC on each of the next `days` days (today first), with how many units. */
export function dailyUnavailable(all: Outage[], now: number, days = 30): { day: string; mw: number; count: number; forced: number }[] {
  const start = Math.floor(now / DAY) * DAY + DAY / 2;
  return Array.from({ length: days }, (_, i) => {
    const at = start + i * DAY;
    const on = all.filter((o) => activeAt(o, at));
    return {
      day: new Date(at).toISOString().slice(0, 10),
      mw: on.reduce((s, o) => s + mw(o), 0),
      count: on.length,
      forced: on.filter((o) => !o.planned).length,
    };
  });
}
