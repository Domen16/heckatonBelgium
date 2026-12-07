/** Wording and numbers for the market overview. Pure functions, so they are tested. */
import type { Ticker } from "@/lib/api/models";

const RULE_TITLE: Record<string, string> = {
  price_spike: "Imbalance price spike",
  negative_price: "Negative imbalance price",
  daily_move: "Daily price move",
  imbalance_extreme: "System imbalance extreme",
  new_document: "New document",
  document_version: "New document version",
  graph_fact: "New fact",
};

/** A short headline for an alert: the rule's name, or the document title / first clause of the summary. */
export function alertTitle(a: { rule: string; title: string | null; summary: string }): string {
  if (["price_spike", "negative_price", "daily_move", "imbalance_extreme"].includes(a.rule)) return RULE_TITLE[a.rule];
  if (a.title) return a.title;
  const first = a.summary.split(/[:;.]\s/)[0];
  return first.length > 80 ? first.slice(0, 77) + "…" : first || RULE_TITLE[a.rule] || "Alert";
}

/** "EUR/MWh" → "€/MWh"; numbers keep up to 2 decimals, money gets a thousands separator. */
export function fmtUnit(unit: string | null | undefined): string {
  if (!unit) return "";
  return unit.replace(/^EUR\b/, "€");
}

export function fmtNumber(v: number, decimals = 2): string {
  return v.toLocaleString("en-GB", { maximumFractionDigits: Math.abs(v) >= 1000 ? 0 : decimals, minimumFractionDigits: 0 });
}

export function fmtValue(v: number | null | undefined, unit: string | null | undefined): string {
  if (v == null) return "";
  if (unit === "EUR") return `€${fmtNumber(v, 0)}`;
  const u = fmtUnit(unit);
  return u ? `${fmtNumber(v)} ${u}` : fmtNumber(v);
}

/** Change against the previous quarter-hour: a percentage for prices, a plain difference for MW
 * (a percentage of a value that crosses zero means nothing). */
export function tickerChange(t: Pick<Ticker, "value" | "previous" | "unit">): { text: string; dir: "up" | "down" | "flat" } | null {
  if (t.previous == null) return null;
  const d = t.value - t.previous;
  const dir = Math.abs(d) < 1e-9 ? "flat" : d > 0 ? "up" : "down";
  if (t.unit === "MW" || t.previous === 0) {
    return { text: `${d > 0 ? "+" : ""}${fmtNumber(d, 1)} ${fmtUnit(t.unit)}`.trim(), dir };
  }
  const pct = (d / Math.abs(t.previous)) * 100;
  return { text: `${pct > 0 ? "+" : ""}${pct.toFixed(1)}%`, dir };
}

/** Round axis ticks that cover [min, max], about `count` of them. */
export function niceTicks(min: number, max: number, count = 5): number[] {
  if (!(max > min)) return [min];
  const raw = (max - min) / count;
  const mag = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= raw) ?? 10 * mag;
  const out: number[] = [];
  for (let v = Math.floor(min / step) * step; v <= max + step * 1e-9; v += step) out.push(Math.round(v * 1e6) / 1e6);
  if (out[out.length - 1] < max) out.push(out[out.length - 1] + step);
  return out;
}

const fmtD = (d: Date) => d.toLocaleDateString("en-GB", { day: "2-digit", month: "short", timeZone: "UTC" });
const fmtT = (d: Date) => d.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit", timeZone: "UTC" });

/** "03 Dec, 09:45–19:00 UTC", "13 Nov 2026" for a date-only alert, "02 Dec 12:00 → 03 Dec 08:00 UTC" across days. */
export function fmtSpan(from: string, to: string | null): string {
  const a = new Date(from);
  const b = to ? new Date(to) : null;
  const midnight = (d: Date) => d.getUTCHours() === 0 && d.getUTCMinutes() === 0;
  if (!b || b.getTime() === a.getTime()) {
    return midnight(a) ? a.toLocaleDateString("en-GB", { day: "2-digit", month: "short", year: "numeric", timeZone: "UTC" }) : `${fmtD(a)}, ${fmtT(a)} UTC`;
  }
  if (midnight(a) && b.getTime() - a.getTime() === 86400000) return fmtD(a);
  if (fmtD(a) === fmtD(b)) return `${fmtD(a)}, ${fmtT(a)}–${fmtT(b)} UTC`;
  return `${fmtD(a)} ${fmtT(a)} → ${fmtD(b)} ${fmtT(b)} UTC`;
}
