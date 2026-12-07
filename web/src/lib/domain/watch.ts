/**
 * The watch form's model: what the form edits, how a template or a stored watch fills it, and how
 * it becomes the API body. Pure functions, so they are tested without rendering anything.
 */
import type { Severity, Watch, WatchTemplate } from "@/lib/api/models";

export const OVERRIDE_KEYS = ["price_above", "price_below", "imbalance_above"] as const;
export type OverrideKey = (typeof OVERRIDE_KEYS)[number];

export interface WatchFormState {
  name: string;
  template: string | null;
  topics: string[];
  publishers: string[];
  products: string[];
  regions: string[];
  rules: string[];
  /** numbers are kept as text while typing; empty = use the rule's own threshold */
  overrides: Record<OverrideKey, string>;
  min_severity: Severity;
  channel: Watch["channel"];
  timing: Watch["timing"];
}

const asText = (v: unknown) => (typeof v === "number" ? String(v) : "");

function overridesText(o: Record<string, unknown> | undefined): Record<OverrideKey, string> {
  return Object.fromEntries(OVERRIDE_KEYS.map((k) => [k, asText(o?.[k])])) as Record<OverrideKey, string>;
}

export function formFromTemplate(t: WatchTemplate | null, name = ""): WatchFormState {
  return {
    name,
    template: t?.key ?? null,
    topics: t?.topics ?? [],
    publishers: t?.publishers ?? [],
    products: t?.products ?? [],
    regions: t?.regions ?? [],
    rules: t?.rules ?? [],
    overrides: overridesText(t?.overrides),
    min_severity: t?.min_severity ?? "notable",
    channel: "feed",
    timing: "instant",
  };
}

export function formFromWatch(w: Watch): WatchFormState {
  return {
    name: w.name,
    template: w.template,
    topics: w.topics,
    publishers: w.publishers,
    products: w.products,
    regions: w.regions,
    rules: w.rules,
    overrides: overridesText(w.overrides),
    min_severity: w.min_severity,
    channel: w.channel,
    timing: w.timing,
  };
}

/** Only filled-in, numeric thresholds are sent. */
export function parseOverrides(o: Record<OverrideKey, string>): Record<string, number> {
  const out: Record<string, number> = {};
  for (const k of OVERRIDE_KEYS) {
    const v = o[k].trim();
    if (v !== "" && !Number.isNaN(Number(v))) out[k] = Number(v);
  }
  return out;
}

/** The fields both POST /watches and PATCH /watches/{id} accept. */
export function toWatchBody(f: WatchFormState) {
  return {
    name: f.name.trim(),
    topics: f.topics,
    publishers: f.publishers,
    products: f.products,
    regions: f.regions,
    rules: f.rules,
    overrides: parseOverrides(f.overrides),
    min_severity: f.min_severity,
    channel: f.channel,
    timing: f.timing,
  };
}
