/** Grouping of market series for the Markets screen, from the series key alone. Pure, so it is tested. */
import type { IntelCard, Severity } from "@/lib/api/models";

export const THEMES = ["Prices", "Balancing", "Generation", "Wind & solar", "Outages", "Cross-border flows", "Other"] as const;
export type Theme = (typeof THEMES)[number];

const ZONES: [RegExp, string][] = [
  [/(^|_)de_lu(_|$)/, "DE-LU"],
  [/(^|_)be(_|$)/, "BE"],
  [/(^|_)fr(_|$)/, "FR"],
  [/(^|_)nl(_|$)/, "NL"],
  [/(^|_)cb(_|$)/, "Cross-border"],
];

export function themeOf(key: string): Theme {
  if (/price|fcr/.test(key)) return "Prices";
  if (/imbalance|marginal|afrr|mfrr/.test(key)) return "Balancing";
  if (/outage/.test(key)) return "Outages";
  if (/flow/.test(key)) return "Cross-border flows";
  if (/solar|wind/.test(key) && /forecast|measured/.test(key)) return "Wind & solar";
  if (/gen_/.test(key)) return "Generation";
  return "Other";
}

export function zoneOf(key: string): string | null {
  return ZONES.find(([re]) => re.test(key))?.[1] ?? null;
}

export interface SeriesRow {
  key: string;
  name: string;
  zone: string | null;
  theme: Theme;
  latest: IntelCard;
  /** most severe flag in the cards given */
  worst: Severity;
  flagged: number;
}

const RANK: Record<Severity, number> = { major: 0, notable: 1, info: 2 };

/** One row per series from its flag cards: newest card, worst severity, how many non-routine flags. */
export function seriesFromCards(cards: IntelCard[]): SeriesRow[] {
  const by = new Map<string, IntelCard[]>();
  for (const c of cards) {
    const k = typeof c.ref?.["series"] === "string" ? (c.ref["series"] as string) : null;
    if (k) by.set(k, [...(by.get(k) ?? []), c]);
  }
  return [...by].map(([key, cs]) => {
    const sorted = [...cs].sort((a, b) => (b.happened_at ?? "").localeCompare(a.happened_at ?? ""));
    const worst = cs.reduce<Severity>((w, c) => (RANK[c.severity] < RANK[w] ? c.severity : w), "info");
    return {
      key,
      name: sorted[0].title.split(":")[0].trim(),
      zone: zoneOf(key),
      theme: themeOf(key),
      latest: sorted[0],
      worst,
      flagged: cs.filter((c) => c.severity !== "info").length,
    };
  });
}

export function groupByTheme(rows: SeriesRow[]): { theme: Theme; rows: SeriesRow[] }[] {
  return THEMES.map((theme) => ({
    theme,
    rows: rows.filter((r) => r.theme === theme).sort((a, b) => RANK[a.worst] - RANK[b.worst] || (a.zone ?? "").localeCompare(b.zone ?? "") || a.name.localeCompare(b.name)),
  })).filter((g) => g.rows.length);
}
