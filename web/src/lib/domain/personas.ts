/**
 * Persona and workspace logic that needs no server: labels, tones, onboarding defaults and layout edits.
 * The personas themselves come from GET /personas (common/personas.json); nothing here names one.
 */
import type { Tone } from "@/components/tone-badge";
import type {
  Availability, FreshnessState, Persona, PersonaWidget, Profile, ProfileIn, RelevanceLevel, WorkspaceWidget,
} from "@/lib/api/persona-models";

export const AVAILABILITY: Record<Availability, { label: string; tone: Tone }> = {
  published: { label: "Published", tone: "success" },
  not_connected: { label: "Not connected yet", tone: "warning" },
  requires_authorized_integration: { label: "Requires authorised integration", tone: "neutral" },
};

export const FRESHNESS: Record<FreshnessState, { label: string; tone: Tone }> = {
  fresh: { label: "Fresh", tone: "success" },
  late: { label: "Late", tone: "warning" },
  stale: { label: "Stale", tone: "danger" },
  no_data: { label: "No data", tone: "neutral" },
};

export const LEVEL: Record<RelevanceLevel, { label: string; tone: Tone }> = {
  high: { label: "High relevance", tone: "danger" },
  medium: { label: "Relevant", tone: "warning" },
  low: { label: "Background", tone: "neutral" },
};

export const FACTOR_LABEL: Record<string, string> = {
  responsibility: "Role",
  products: "Products",
  geography: "Countries",
  companies: "Companies",
  technologies: "Technologies",
  topics: "Topics",
  significance: "Significance",
  data_quality: "Data quality",
  recency: "Recency",
};

/** A number as the workspace shows it: thousands separated, at most 2 decimals, small numbers keep 2. */
export function fmtValue(v: number | null | undefined): string {
  if (v === null || v === undefined || Number.isNaN(v)) return "–";
  const a = Math.abs(v);
  return v.toLocaleString("en-GB", { maximumFractionDigits: a >= 100 ? 0 : a >= 10 ? 1 : 2 });
}

export function toggle<T>(list: T[], item: T): T[] {
  return list.includes(item) ? list.filter((x) => x !== item) : [...list, item];
}

/** The onboarding form for a new user: the persona's own defaults, nothing followed yet. */
export function formFromPersona(p: Pick<Persona, "key" | "markets" | "countries" | "products" | "topics" | "technologies">): ProfileIn {
  return {
    persona: p.key,
    markets: [...p.markets],
    countries: [...p.countries],
    products: [...p.products],
    companies: [],
    technologies: [...p.technologies],
    topics: [...p.topics],
    briefing_frequency: "daily",
    create_alerts: true,
  };
}

/** The settings form for an existing profile. */
export function formFromProfile(p: Profile): ProfileIn {
  return {
    persona: p.persona,
    markets: [...p.markets],
    countries: [...p.countries],
    products: [...p.products],
    companies: [...p.companies],
    technologies: [...p.technologies],
    topics: [...p.topics],
    briefing_frequency: p.briefing_frequency,
    create_alerts: false,
  };
}

/**
 * Switching persona in the form: take the new persona's defaults for what the user has not changed from the old
 * persona's defaults, keep what they chose themselves, and always keep followed companies.
 */
export function switchPersona(
  form: ProfileIn,
  from: Pick<Persona, "markets" | "countries" | "products" | "topics" | "technologies"> | undefined,
  to: Pick<Persona, "key" | "markets" | "countries" | "products" | "topics" | "technologies">,
): ProfileIn {
  const same = (a: string[], b: string[]) => a.length === b.length && a.every((x) => b.includes(x));
  const pick = (field: "markets" | "countries" | "products" | "topics" | "technologies") =>
    !from || same(form[field], from[field]) ? [...to[field]] : form[field];
  return {
    ...form,
    persona: to.key,
    markets: pick("markets"),
    countries: pick("countries"),
    products: pick("products"),
    topics: pick("topics"),
    technologies: pick("technologies"),
  };
}

/** Layout editing: move one widget up (-1) or down (+1). Out of range is a no-op. */
export function moveWidget<T>(list: T[], index: number, dir: -1 | 1): T[] {
  const to = index + dir;
  if (index < 0 || index >= list.length || to < 0 || to >= list.length) return list;
  const next = [...list];
  [next[index], next[to]] = [next[to], next[index]];
  return next;
}

export function setHidden(list: WorkspaceWidget[], index: number, hidden: boolean): WorkspaceWidget[] {
  return list.map((w, i) => (i === index ? { ...w, hidden } : w));
}

/** What PUT /me/profile/widgets takes: only type, title, params and hidden. */
export function layoutBody(list: WorkspaceWidget[]): PersonaWidget[] {
  return list.map((w) => ({ type: w.type, title: w.title, params: w.params, hidden: w.hidden }));
}

/** Widget params are free-form JSON from the registry: read them defensively. */
export function stringList(params: Record<string, unknown>, key: string): string[] {
  const v = params[key];
  return Array.isArray(v) ? v.filter((x): x is string => typeof x === "string") : [];
}

export function numberParam(params: Record<string, unknown>, key: string, fallback: number): number {
  const v = params[key];
  return typeof v === "number" && Number.isFinite(v) ? v : fallback;
}

/** Wide widgets take two grid columns on large screens. */
export const WIDE: ReadonlySet<string> = new Set(["metrics", "anomalies", "compare", "intel", "stakeholders", "briefing", "capacity"]);
