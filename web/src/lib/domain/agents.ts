/**
 * The agents of market-radar as the operations page shows them. The API only knows keys; names,
 * descriptions and pipeline stages are presentation and live here.
 */
import type { AgentKey, AgentRef, HealthState, Outcome } from "@/lib/api/models";
import type { Tone } from "@/components/tone-badge";

export type Stage = "collect" | "understand" | "write" | "check" | "deliver";

export interface AgentInfo {
  name: string;
  /** what it does, in one line */
  does: string;
  stage: Stage;
  /** true when it calls a language model (and so costs money) */
  llm: boolean;
}

export const AGENT_INFO: Record<AgentKey, AgentInfo> = {
  onboarding: { name: "Onboarding agent", does: "Checks a new source's URL, robots.txt and terms, and drafts its config", stage: "collect", llm: false },
  collector: { name: "Collector", does: "Fetches approved sources on schedule and stores new items", stage: "collect", llm: false },
  detector: { name: "Change detector", does: "Finds price spikes, new documents and new facts worth an alert", stage: "understand", llm: false },
  graph: { name: "Graph extractor", does: "Reads documents and draws facts into the knowledge graph", stage: "understand", llm: true },
  positions: { name: "Positions reader", does: "Finds what each company has said about a topic", stage: "understand", llm: true },
  companies: { name: "Company classifier", does: "Sorts new organisation names into types (TSO, regulator, …)", stage: "understand", llm: true },
  resolver: { name: "Entity resolver", does: "Suggests which graph bubbles are the same thing", stage: "understand", llm: true },
  news: { name: "News agent", does: "Groups the week's news into stories, ranks them for Elia by clear rules and writes one checked line per top story", stage: "understand", llm: true },
  financial: { name: "Financial agent", does: "Reads company releases and news for verified results, guidance, capital increases, bonds and ratings", stage: "understand", llm: true },
  geopolitics: { name: "Geopolitical agent", does: "Reads news and EU policy for verified gas-supply, sanctions, supply-chain, infrastructure-security and conflict signals that reach the grid", stage: "understand", llm: true },
  technology: { name: "Technology agent", does: "Reads storage, hydrogen, offshore/HVDC, solar, EV and grid-tech news for verified milestones, capacities and costs", stage: "understand", llm: true },
  strategy: { name: "Strategic impact agent", does: "Maps verified cards to business areas, groups signals across sources into risks and opportunities, and writes checked notes on what a TSO could look into", stage: "write", llm: true },
  report: { name: "Reporting agent", does: "Builds the numbered weekly report from verified cards and strategy items, and keeps the register of recommendations and what people did with them (no model)", stage: "write", llm: false },
  ask: { name: "Q&A agent", does: "Answers questions from approved sources, citing each sentence", stage: "write", llm: true },
  digest: { name: "Digest writer", does: "Writes each watch's periodic digest", stage: "write", llm: true },
  briefer: { name: "Meeting briefer", does: "Writes pre-meeting briefings on a company", stage: "write", llm: true },
  verifier: { name: "Verifier", does: "A second model checks every cited sentence; unsupported ones are removed", stage: "check", llm: true },
  evals: { name: "Evaluator", does: "Runs the test question set and tracks the error rate", stage: "check", llm: true },
  delivery: { name: "Delivery", does: "Sends alerts, digests and answers to Teams, e-mail and WhatsApp", stage: "deliver", llm: false },
};

export const AGENT_KEYS = Object.keys(AGENT_INFO) as AgentKey[];

export const STAGES: { key: Stage; label: string; hint: string }[] = [
  { key: "collect", label: "Collect", hint: "Bring approved data in" },
  { key: "understand", label: "Understand", hint: "Find changes and facts" },
  { key: "write", label: "Write", hint: "Answers, digests, briefs" },
  { key: "check", label: "Check", hint: "Verify every sentence" },
  { key: "deliver", label: "Deliver", hint: "To each person's channel" },
];

export function isAgentKey(s: unknown): s is AgentKey {
  return typeof s === "string" && Object.hasOwn(AGENT_INFO, s);
}

export const HEALTH_TONE: Record<HealthState, Tone> = {
  healthy: "success",
  attention: "warning",
  degraded: "warning",
  failing: "danger",
  idle: "neutral",
};

export const OUTCOME_TONE: Record<Outcome, Tone> = {
  ok: "success",
  warning: "warning",
  error: "danger",
  neutral: "neutral",
};

/** Where an action leads in this app, if anywhere. */
export function eventHref(e: { run_id: string | null; ref: AgentRef | null }): string | null {
  if (e.run_id) return `/agents/runs/${e.run_id}`;
  if (e.ref?.type === "source") return `/sources/${e.ref.id}`;
  if (e.ref?.type === "run") return `/agents/runs/${e.ref.id}`;
  if (e.ref?.type === "report") return `/reports/${e.ref.id}`;
  if (e.ref?.type === "recommendation") return `/reports#rec-${e.ref.id}`;
  return null;
}

/** Heatmap fill strength 0..1. Square-root scale so one busy hour does not wash out the rest. */
export function heatLevel(count: number, max: number): number {
  if (count <= 0 || max <= 0) return 0;
  return 0.18 + 0.82 * Math.sqrt(count / max);
}

/** The label of a heatmap column: hours for a day, day + hour for a week, the day for a month. */
export function bucketLabel(startIso: string, index: number, bucketSeconds: number): string {
  const from = new Date(new Date(startIso).getTime() + index * bucketSeconds * 1000);
  const to = new Date(from.getTime() + bucketSeconds * 1000);
  const day = from.toLocaleDateString("en-GB", { day: "2-digit", month: "short", timeZone: "UTC" });
  if (bucketSeconds >= 86400) return day;
  const hh = (d: Date) => d.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit", timeZone: "UTC" });
  return `${day}, ${hh(from)}–${hh(to)} UTC`;
}

export function fmtMetric(value: number | null, unit: "count" | "usd" | "pct"): string {
  if (value == null) return "–";
  if (unit === "pct") return `${(value * 100).toFixed(value >= 0.995 || value === 0 ? 0 : 1)}%`;
  if (unit === "usd") return value === 0 ? "$0" : value < 0.01 ? `$${value.toFixed(5)}` : `$${value.toFixed(2)}`;
  return value.toLocaleString("en-GB");
}

export function fmtTokens(n: number): string {
  if (n < 1000) return String(n);
  if (n < 1_000_000) return `${(n / 1000).toFixed(n < 10_000 ? 1 : 0)}k`;
  return `${(n / 1_000_000).toFixed(1)}M`;
}
