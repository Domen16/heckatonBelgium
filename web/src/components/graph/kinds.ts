import type { LucideIcon } from "lucide-react";
import { Bot, Building2, ChartColumnBig, FileText, Landmark, Scale, UtilityPole, Zap } from "lucide-react";

/**
 * The groups of the knowledge graph: one per kind of bubble, plus the agents that drew the lines.
 * Colours follow the kind, never its position on screen. Slots 1-7 are the validated categorical
 * palette (light and dark stepped separately, both checked for colour-blind separation); documents
 * are the neutral "other" grey because they are the most numerous and the least interesting.
 * The CSS variables --kind-* in globals.css carry the same values for the 2D views.
 */
export type GroupKey = "event" | "regulator" | "tso" | "product" | "regulation" | "organisation" | "document" | "agent";

export interface GroupStyle {
  key: GroupKey;
  /** group title, plural */
  label: string;
  /** one bubble of it */
  singular: string;
  light: string;
  dark: string;
  icon: LucideIcon;
}

/** In display order (legend, layers, list). */
export const GROUPS: GroupStyle[] = [
  { key: "event", label: "Alerts", singular: "Alert", light: "#f47230", dark: "#e76624", icon: Zap },
  { key: "regulator", label: "Regulators", singular: "Regulator", light: "#f2a600", dark: "#d28e05", icon: Landmark },
  { key: "tso", label: "TSOs", singular: "TSO", light: "#00b894", dark: "#00a888", icon: UtilityPole },
  { key: "product", label: "Markets", singular: "Market", light: "#6a4ce2", dark: "#9887ef", icon: ChartColumnBig },
  { key: "regulation", label: "Rules & regulations", singular: "Rule / regulation", light: "#008a17", dark: "#0aac23", icon: Scale },
  { key: "organisation", label: "Companies", singular: "Company / organisation", light: "#257de0", dark: "#338ced", icon: Building2 },
  { key: "document", label: "Documents", singular: "Document", light: "#8a8a8a", dark: "#8f8f8f", icon: FileText },
  { key: "agent", label: "Agents", singular: "Agent", light: "#ee7fac", dark: "#e24d8b", icon: Bot },
];

const BY_KEY = new Map(GROUPS.map((g) => [g.key, g]));

export function isGroupKey(k: string): k is GroupKey {
  return BY_KEY.has(k as GroupKey);
}

export function groupStyle(kind: string): GroupStyle {
  return BY_KEY.get(kind as GroupKey) ?? { key: "document", label: kind, singular: kind, light: "#8a8a8a", dark: "#8f8f8f", icon: FileText };
}

/** Kept for the 2D views: label + a theme-aware CSS colour. */
export function kindStyle(kind: string): { label: string; color: string } {
  const g = groupStyle(kind);
  return { label: g.singular, color: isGroupKey(kind) ? `var(--kind-${kind})` : g.light };
}

export const KIND_STYLE: Record<string, { label: string; color: string }> = Object.fromEntries(
  GROUPS.filter((g) => g.key !== "agent").map((g) => [g.key, kindStyle(g.key)]),
);

export function predicateLabel(p: string): string {
  return p.replace(/_/g, " ");
}
