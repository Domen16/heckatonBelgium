/**
 * How the agents connect: who hands what to whom, where each agent's work shows up in the app, and which
 * agents feed each subject area. Presentation only (the API knows agent keys, not this map); it follows the
 * order of scripts/run_daily.ps1 and the tables each agent reads.
 */
import type { AgentKey } from "@/lib/api/models";
import type { Area } from "@/lib/areas";
import { AGENT_INFO, STAGES, type Stage } from "./agents";

export interface Handoff {
  from: AgentKey;
  to: AgentKey;
  /** what passes along, in a few words */
  what: string;
  /** "check": the target checks or tests the source's work instead of building on it */
  kind: "data" | "check";
}

export const HANDOFFS: Handoff[] = [
  { from: "onboarding", to: "collector", what: "approved source settings", kind: "data" },
  { from: "collector", to: "detector", what: "new data and documents", kind: "data" },
  { from: "collector", to: "graph", what: "new documents", kind: "data" },
  { from: "collector", to: "positions", what: "company and regulator pages", kind: "data" },
  { from: "collector", to: "technology", what: "technology documents", kind: "data" },
  { from: "collector", to: "geopolitics", what: "news and EU policy", kind: "data" },
  { from: "collector", to: "financial", what: "company releases", kind: "data" },
  { from: "collector", to: "news", what: "news articles", kind: "data" },
  { from: "graph", to: "resolver", what: "new names", kind: "data" },
  { from: "graph", to: "companies", what: "new organisations", kind: "data" },
  { from: "graph", to: "detector", what: "new verified facts", kind: "data" },
  { from: "companies", to: "positions", what: "which names are companies", kind: "data" },
  { from: "detector", to: "strategy", what: "alerts as cards", kind: "data" },
  { from: "positions", to: "strategy", what: "positions as cards", kind: "data" },
  { from: "technology", to: "strategy", what: "technology signals", kind: "data" },
  { from: "geopolitics", to: "strategy", what: "geopolitical signals", kind: "data" },
  { from: "financial", to: "strategy", what: "financial facts", kind: "data" },
  { from: "news", to: "strategy", what: "ranked stories", kind: "data" },
  { from: "graph", to: "ask", what: "verified facts", kind: "data" },
  { from: "positions", to: "briefer", what: "company positions", kind: "data" },
  { from: "detector", to: "digest", what: "changes per watch", kind: "data" },
  { from: "strategy", to: "report", what: "risks, opportunities, notes", kind: "data" },
  { from: "ask", to: "verifier", what: "every cited sentence", kind: "check" },
  { from: "digest", to: "verifier", what: "every cited sentence", kind: "check" },
  { from: "briefer", to: "verifier", what: "every cited sentence", kind: "check" },
  { from: "strategy", to: "verifier", what: "every note", kind: "check" },
  { from: "evals", to: "ask", what: "test questions", kind: "check" },
  { from: "verifier", to: "delivery", what: "checked answers and digests", kind: "data" },
  { from: "detector", to: "delivery", what: "alerts for watches", kind: "data" },
];

/** LLM agents in "understand" whose sentences the verifier also checks (not drawn, to keep the map readable). */
export const ALSO_VERIFIED: AgentKey[] = ["graph", "positions", "technology", "geopolitics", "financial", "news"];

export function upstream(key: AgentKey): Handoff[] {
  return HANDOFFS.filter((h) => h.to === key);
}

export function downstream(key: AgentKey): Handoff[] {
  return HANDOFFS.filter((h) => h.from === key);
}

/** Where an agent's work can be seen in the app. */
export const AGENT_OUTPUTS: Record<AgentKey, { label: string; href: string }[]> = {
  onboarding: [{ label: "Add a source", href: "/sources/onboard" }, { label: "Sources", href: "/sources" }],
  collector: [{ label: "Sources and their health", href: "/sources" }, { label: "Markets", href: "/areas/markets" }],
  detector: [{ label: "Feed", href: "/feed" }, { label: "Overview alerts", href: "/overview" }, { label: "Grid & outages", href: "/areas/grid" }],
  graph: [{ label: "Knowledge graph", href: "/graph" }, { label: "Wiki", href: "/wiki" }],
  positions: [{ label: "Companies", href: "/areas/companies" }, { label: "Regulation", href: "/areas/regulation" }],
  companies: [{ label: "Companies", href: "/areas/companies" }, { label: "Graph review", href: "/graph?tab=review" }],
  resolver: [{ label: "Merge suggestions", href: "/graph?tab=merges" }, { label: "Review queue", href: "/review" }],
  technology: [{ label: "Technology", href: "/areas/technology" }],
  geopolitics: [{ label: "Geopolitics", href: "/areas/geopolitics" }],
  financial: [{ label: "Companies", href: "/areas/companies" }],
  news: [{ label: "Overview", href: "/overview" }],
  strategy: [{ label: "Strategic impact", href: "/strategy" }],
  report: [{ label: "Reports", href: "/reports" }],
  ask: [{ label: "Ask", href: "/ask" }],
  digest: [{ label: "Digests", href: "/digests" }],
  briefer: [{ label: "Companies", href: "/areas/companies" }],
  verifier: [{ label: "Checks on each answer (open a run below)", href: "/agents?agent=verifier#activity" }],
  evals: [{ label: "Error rate over time (open a run below)", href: "/agents?agent=evals#activity" }],
  delivery: [{ label: "Watches and their channels", href: "/watches" }],
};

/** The agents whose work fills each area screen, first = main one. */
export const AREA_AGENTS: Record<Area["key"], AgentKey[]> = {
  markets: ["collector", "detector", "strategy"],
  regulation: ["positions", "detector", "graph", "strategy"],
  companies: ["companies", "positions", "financial", "briefer"],
  grid: ["collector", "detector", "strategy"],
  technology: ["technology", "strategy"],
  geopolitics: ["geopolitics", "strategy"],
};

// ---------------------------------------------------------------- the hand-off map's layout
/** Top-to-bottom order inside each stage column, chosen so arrows cross as little as possible. */
const ORDER: Record<Stage, AgentKey[]> = {
  collect: ["onboarding", "collector"],
  understand: ["graph", "resolver", "companies", "positions", "detector", "technology", "geopolitics", "financial", "news"],
  write: ["ask", "briefer", "digest", "strategy", "report"],
  check: ["evals", "verifier"],
  deliver: ["delivery"],
};

export const MAP = { width: 1000, colWidth: 168, nodeH: 44, gap: 12, top: 34 } as const;

export interface MapNode {
  key: AgentKey;
  x: number;
  y: number;
}

/** Node positions in a 1000-wide coordinate space; each column is centred vertically. */
export function mapLayout(): { nodes: Record<AgentKey, MapNode>; height: number } {
  const step = (MAP.width - MAP.colWidth) / (STAGES.length - 1);
  const rows = Math.max(...Object.values(ORDER).map((o) => o.length));
  const height = MAP.top + rows * (MAP.nodeH + MAP.gap) + 8;
  const nodes = {} as Record<AgentKey, MapNode>;
  STAGES.forEach((s, col) => {
    // agents the API knows but ORDER forgot still get a place, at the bottom of their stage
    const keys = [...ORDER[s.key], ...(Object.keys(AGENT_INFO) as AgentKey[]).filter((k) => AGENT_INFO[k].stage === s.key && !ORDER[s.key].includes(k))];
    const colH = keys.length * (MAP.nodeH + MAP.gap) - MAP.gap;
    const y0 = MAP.top + (height - MAP.top - 8 - colH) / 2;
    keys.forEach((k, i) => (nodes[k] = { key: k, x: col * step, y: y0 + i * (MAP.nodeH + MAP.gap) }));
  });
  return { nodes, height };
}

/** The SVG path of one hand-off: forward edges curve right, same-column ones loop on the left, backward ones on the right. */
export function edgePath(a: MapNode, b: MapNode): string {
  const { colWidth: w, nodeH: h } = MAP;
  const ay = a.y + h / 2;
  const by = b.y + h / 2;
  if (b.x > a.x) {
    const x1 = a.x + w, x2 = b.x, dx = (x2 - x1) / 2;
    return `M ${x1} ${ay} C ${x1 + dx} ${ay}, ${x2 - dx} ${by}, ${x2} ${by}`;
  }
  if (b.x === a.x) {
    const bend = 18 + Math.min(40, Math.abs(by - ay) / 6);
    return `M ${a.x} ${ay} C ${a.x - bend} ${ay}, ${b.x - bend} ${by}, ${b.x} ${by}`;
  }
  const x1 = a.x + w / 2, x2 = b.x + w / 2;
  const lift = Math.min(a.y, b.y) - 14;
  return `M ${x1} ${a.y} C ${x1} ${lift}, ${x2} ${lift}, ${x2} ${b.y}`;
}
