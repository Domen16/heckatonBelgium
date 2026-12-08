import type { Tone } from "@/components/tone-badge";

/** Strategic Impact Intelligence (GET /strategy/*). Every part of an item says what it is:
 *  verified (facts: the cards), inferred (code rules), assumption (generic TSO functions), prediction (checked model text). */
export type StrategyKind = "risk" | "opportunity" | "watch";
export type Level = "high" | "medium" | "low";
export type Horizon = "now" | "months" | "years";
export type EvidenceStatus = "verified" | "inferred" | "assumption" | "prediction";

export interface StrategyRun {
  id: number; started_at: string; finished_at: string; cards_read: number; items: number; narratives: number;
  cost_usd: number; window_days: number;
}
export interface StrategySource { publisher: string; url: string | null; published_at: string | null }
export interface StrategyEvidence {
  id: string; category: string; kind: string; title: string; headline: string | null; text: string | null;
  severity: "major" | "notable" | "info"; happened_at: string | null; sources: StrategySource[];
  topics: string[]; topics_by_keyword: boolean; impact: Record<string, string[]>;
}
export interface StrategyLink { type: string; value: string | number; why: string; status: string; cards?: number; categories?: number; publishers?: number }
export interface StrategyConsider { department: string; action: string; cards?: string[] }
export interface StrategyItem {
  id: number; run_id: number; kind: StrategyKind; pattern: string; title: string; summary: string; severity: Level;
  confidence: Level; horizon: Horizon; score: number; areas: { key: string; name: string; rules: string[] }[];
  departments: string[]; topics: string[]; company_ids: number[]; links: StrategyLink[];
  rationale: { kind?: { risk_signals: string[]; opportunity_signals: string[] }; severity?: string[]; confidence?: string; horizon?: string };
  first_seen: string | null; last_seen: string | null; why: string | null; next: string | null;
  consider: StrategyConsider[] | null; narrative_model: string | null; evidence_count: number;
  lead?: { id: string; category: string; title: string }[];
}
export interface StrategyItemDetail extends StrategyItem {
  evidence: StrategyEvidence[];
  organisations: { id: number; name: string; kind: string }[];
  graph: { id: number; relation_type: string; status: string; subject_id: number; subject: string; predicate: string; object_id: number; object: string; quote: string | null; published_at: string | null; publisher: string; url: string | null }[];
  related: { id: number; kind: StrategyKind; title: string; severity: Level }[];
  labels: Record<EvidenceStatus, string>;
}
export interface StrategyArea { key: string; name: string; items: number; risk: number; opportunity: number; watch: number; high: number; top: { id: number; title: string; kind: StrategyKind; severity: Level }[] }
export interface StrategyOverview {
  run: StrategyRun | null; items?: number; kinds?: Record<StrategyKind, number>; severity?: Record<Level, number>;
  horizons?: Record<Horizon, number>; patterns?: Record<string, number>; areas: StrategyArea[];
  departments?: Record<string, number>; labels: Record<EvidenceStatus, string>; note?: string;
}
export interface StrategyItems { run: StrategyRun | null; count: number; items: StrategyItem[]; labels: Record<EvidenceStatus, string> }
export interface BriefPick { id: number; title: string; severity: Level; confidence: Level; horizon: Horizon; areas: string[]; why: string | null; summary: string }
export interface StrategyBriefing {
  run: StrategyRun | null; note?: string; generated_from?: string;
  headline?: { items: number; risks: number; opportunities: number; high: number; act_now: number };
  top_risks?: BriefPick[]; top_opportunities?: BriefPick[];
  new_since_last_run?: { id: number; title: string; kind: StrategyKind }[];
  areas?: { name: string; items: number }[];
  by_department?: Record<string, { item_id: number; item: string; action: string }[]>;
  caveats?: string[]; labels?: Record<EvidenceStatus, string>;
}

export const KIND: Record<StrategyKind, { label: string; tone: Tone }> = {
  risk: { label: "Risk", tone: "danger" },
  opportunity: { label: "Opportunity", tone: "success" },
  watch: { label: "Watch", tone: "info" },
};
export const LEVEL_TONE: Record<Level, Tone> = { high: "danger", medium: "warning", low: "neutral" };
export const CONF_TONE: Record<Level, Tone> = { high: "success", medium: "info", low: "neutral" };
export const HORIZON: Record<Horizon, string> = { now: "Now (weeks)", months: "Months", years: "Years" };
export const STATUS: Record<EvidenceStatus, { label: string; tone: Tone }> = {
  verified: { label: "Verified fact", tone: "success" },
  inferred: { label: "Inferred by rules", tone: "info" },
  assumption: { label: "Assumption", tone: "warning" },
  prediction: { label: "Prediction (checked)", tone: "neutral" },
};
export const PATTERN: Record<string, string> = {
  topic_cluster: "Same topic across sources",
  company_cluster: "Same organisation across sources",
  market_cluster: "Unusual market days",
  same_day: "Same day",
  single: "Single signal",
};
export const CATEGORY: Record<string, string> = {
  market: "Markets", regulatory: "Regulation", companies: "Companies", outages: "Outages", financial: "Financial",
  gridmix: "Generation & demand", news: "News", technology: "Technology", geopolitics: "Geopolitics",
  infrastructure: "Procurement",
};

export type CitePart = { text: string } | { card: string; n: number };

/** Splits model text with [card:<id>] markers into text and numbered references to the item's evidence list. Pure. */
export function splitCards(text: string | null | undefined, order: string[]): CitePart[] {
  if (!text) return [];
  const out: CitePart[] = [];
  const re = /\[card:([^\]]+)\]/g;
  let last = 0;
  for (let m = re.exec(text); m; m = re.exec(text)) {
    if (m.index > last) out.push({ text: text.slice(last, m.index) });
    const i = order.indexOf(m[1]);
    out.push({ card: m[1], n: i >= 0 ? i + 1 : 0 });
    last = m.index + m[0].length;
  }
  if (last < text.length) out.push({ text: text.slice(last) });
  return out;
}

/** Model text without its citation markers (for list views). Pure. */
export const stripCards = (text: string | null | undefined) => (text ?? "").replace(/\s*\[card:[^\]]+\]/g, "").trim();

export const evidenceAnchor = (cardId: string) => `ev-${cardId.replace(/[^a-zA-Z0-9]+/g, "-")}`;
