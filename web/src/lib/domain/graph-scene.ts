/**
 * Turns a neighbourhood from the API into the grouped scene the 3D and list views draw:
 * the centre bubble, one group per kind of bubble around it, and the agents that drew the lines.
 * Everything here is plain data and maths, so it is tested without a browser.
 */
import type { AgentKey, GraphAlert, GraphEdge, Neighbourhood } from "@/lib/api/models";
import { AGENT_INFO } from "@/lib/domain/agents";
import { GROUPS, isGroupKey, type GroupKey } from "@/components/graph/kinds";

export interface SceneNode {
  id: number;
  kind: GroupKey;
  name: string;
  lines: number;
  country: string | null;
  alert: GraphAlert | null;
  /** set on the agent bubbles (negative ids) */
  agent: AgentKey | null;
}

export interface SceneLink {
  key: string;
  source: number;
  target: number;
  /** touches the centre: drawn solid; other lines are drawn dashed */
  primary: boolean;
  /** the verified lines between the two bubbles (empty for an agent link) */
  edges: GraphEdge[];
}

export interface SceneGroup {
  key: GroupKey;
  /** the bubbles drawn, most-connected first */
  members: SceneNode[];
  /** bubbles of this group in the neighbourhood, drawn or not */
  total: number;
}

export interface AgentWork {
  agent: AgentKey;
  /** the verified lines this agent is responsible for */
  edgeIds: number[];
  /** e.g. "drew 42 lines" */
  summary: string;
}

export interface Scene {
  center: SceneNode;
  groups: SceneGroup[];
  links: SceneLink[];
  nodes: Map<number, SceneNode>;
  agents: AgentWork[];
}

const AGENT_ID: Record<"graph" | "verifier" | "detector", number> = { graph: -1, verifier: -2, detector: -3 };

/** Which agents made the lines on screen, from each line's own provenance. */
export function agentWork(edges: GraphEdge[]): AgentWork[] {
  const out: AgentWork[] = [];
  const alerts = edges.filter((e) => e.change_id != null);
  const changes = new Set(alerts.map((e) => e.change_id));
  if (alerts.length)
    out.push({ agent: "detector", edgeIds: alerts.map((e) => e.id), summary: `raised ${changes.size} alert${changes.size === 1 ? "" : "s"} shown here` });
  if (edges.length) {
    const byLlm = edges.filter((e) => e.origin === "extracted").length;
    out.push({
      agent: "graph",
      edgeIds: edges.map((e) => e.id),
      summary: `drew ${edges.length} line${edges.length === 1 ? "" : "s"}` + (byLlm ? ` (${byLlm} read from documents)` : " (all by fixed rules)"),
    });
  }
  const checked = edges.filter((e) => e.verifier_model);
  if (checked.length)
    out.push({ agent: "verifier", edgeIds: checked.map((e) => e.id), summary: `checked ${checked.length} line${checked.length === 1 ? "" : "s"} against the quote` });
  return out;
}

export function buildScene(data: Neighbourhood, opts: { maxPerGroup?: number; keep?: ReadonlySet<number> } = {}): Scene {
  const max = opts.maxPerGroup ?? 16;
  const nodes = new Map<number, SceneNode>();
  for (const n of data.nodes)
    nodes.set(n.id, {
      id: n.id,
      kind: isGroupKey(n.kind) ? n.kind : "document",
      name: n.name,
      lines: n.lines,
      country: n.country,
      alert: n.alert ?? null,
      agent: null,
    });
  const center = nodes.get(data.center) ?? { id: data.center, kind: "document" as GroupKey, name: `#${data.center}`, lines: 0, country: null, alert: null, agent: null };
  nodes.set(center.id, center);

  const agents = agentWork(data.edges);
  for (const a of agents) {
    const id = AGENT_ID[a.agent as keyof typeof AGENT_ID];
    nodes.set(id, { id, kind: "agent", name: AGENT_INFO[a.agent].name, lines: a.edgeIds.length, country: null, alert: null, agent: a.agent });
  }

  const groups: SceneGroup[] = [];
  for (const g of GROUPS) {
    const all = [...nodes.values()].filter((n) => n.kind === g.key && n.id !== center.id);
    if (!all.length) continue;
    all.sort((a, b) => b.lines - a.lines || a.name.localeCompare(b.name));
    const shown = all.slice(0, max);
    for (const n of all.slice(max)) if (opts.keep?.has(n.id)) shown.push(n);
    groups.push({ key: g.key, members: shown, total: all.length });
  }

  const pairs = new Map<string, SceneLink>();
  for (const e of data.edges) {
    if (!nodes.has(e.source) || !nodes.has(e.target) || e.source === e.target) continue;
    const [a, b] = e.source < e.target ? [e.source, e.target] : [e.target, e.source];
    const key = `${a}-${b}`;
    const link = pairs.get(key) ?? { key, source: e.source, target: e.target, primary: a === center.id || b === center.id, edges: [] };
    link.edges.push(e);
    pairs.set(key, link);
  }
  for (const a of agents) {
    const id = AGENT_ID[a.agent as keyof typeof AGENT_ID];
    pairs.set(`agent${id}`, { key: `agent${id}`, source: id, target: center.id, primary: false, edges: [] });
  }

  return { center, groups, links: [...pairs.values()], nodes, agents };
}

/** Bubbles whose name contains every word of the query (case and accents ignored). */
export function matchNodes(scene: Scene, q: string): Set<number> {
  const fold = (s: string) => s.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();
  const words = fold(q).split(/\s+/).filter(Boolean);
  const out = new Set<number>();
  if (!words.length) return out;
  for (const n of scene.nodes.values()) {
    const name = fold(n.name);
    if (words.every((w) => name.includes(w))) out.add(n.id);
  }
  return out;
}

// ---- layout ---------------------------------------------------------------------------------

export type Vec3 = [number, number, number];

export interface PlacedGroup {
  key: GroupKey;
  /** the cluster's centre */
  at: Vec3;
  /** the cluster's radius (all its bubbles are inside) */
  r: number;
}

export interface Placement {
  pos: Map<number, Vec3>;
  groups: PlacedGroup[];
  /** radius of the free space around the centre bubble */
  centerR: number;
  /** distance from the origin to the far side of the furthest cluster */
  extent: number;
}

/** Room kept around the centre bubble. */
export const CENTER_R = 2.6;
/** Distance between neighbouring bubbles inside a cluster. */
const SPACING = 2.1;
const GAP = 1.6;

/** Bubble radius: bigger for bubbles with more lines. */
export function bubbleRadius(lines: number): number {
  return Math.min(0.85, 0.45 + Math.sqrt(lines) * 0.06);
}

/** n evenly spread directions on a unit sphere (Fibonacci sphere). */
export function fibonacciSphere(n: number): Vec3[] {
  const out: Vec3[] = [];
  for (let i = 0; i < n; i++) {
    const y = n === 1 ? 0 : 1 - (2 * (i + 0.5)) / n;
    const r = Math.sqrt(1 - y * y);
    const th = i * 2.399963229728653; // golden angle
    out.push([Math.cos(th) * r, y, Math.sin(th) * r]);
  }
  return out;
}

/**
 * Offsets for n bubbles packed in a ball: one in the middle, then shells of growing radius,
 * each holding as many bubbles as fit at SPACING apart.
 */
export function ballOffsets(n: number): Vec3[] {
  const out: Vec3[] = [[0, 0, 0]];
  for (let shell = 1; out.length < n; shell++) {
    const r = shell * SPACING;
    const fits = Math.max(4, Math.floor((4 * Math.PI * r * r) / (SPACING * SPACING * 1.25)));
    const take = Math.min(fits, n - out.length);
    // a part-filled shell still uses the spacing of a full one, so its bubbles don't bunch up
    const dirs = fibonacciSphere(Math.max(take, Math.min(fits, 6)));
    for (let i = 0; i < take; i++) out.push([dirs[i][0] * r, dirs[i][1] * r, dirs[i][2] * r]);
  }
  return out.slice(0, n);
}

export function clusterRadius(n: number): number {
  const offs = ballOffsets(Math.max(1, n));
  return Math.max(...offs.map(([x, y, z]) => Math.hypot(x, y, z))) + 1.1;
}

const dist = (a: Vec3, b: Vec3) => Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]);

/**
 * The centre bubble at the origin; each group a cluster of bubbles around it, the clusters spread
 * evenly over a sphere (flattened a little, screens are wide), pushed out until no two touch.
 */
export function layoutScene(scene: Scene, visible: ReadonlySet<GroupKey>): Placement {
  const groups = scene.groups.filter((g) => visible.has(g.key));
  const radii = groups.map((g) => clusterRadius(g.members.length));
  // directions spread over a sphere, squashed in depth (z) and a little in height: the network is
  // seen from the front, so clusters behind one another would hide each other
  const dirs = fibonacciSphere(Math.max(groups.length, 2)).map(([x, y, z]) => {
    const v: Vec3 = [x, y * 0.8, z * 0.45];
    const l = Math.hypot(...v) || 1;
    return [v[0] / l, v[1] / l, v[2] / l] as Vec3;
  });
  let R = CENTER_R + GAP + Math.max(0, ...radii);
  let centres: Vec3[] = [];
  for (let tries = 0; tries < 60; tries++) {
    centres = groups.map((_, i) => {
      // every cluster on the same shell, its own size added so big ones don't swallow the centre
      const d = R + radii[i] * 0.35;
      return [dirs[i][0] * d, dirs[i][1] * d, dirs[i][2] * d];
    });
    let ok = true;
    for (let i = 0; i < groups.length && ok; i++)
      for (let j = i + 1; j < groups.length; j++)
        if (dist(centres[i], centres[j]) < radii[i] + radii[j] + GAP) {
          ok = false;
          break;
        }
    if (ok) break;
    R *= 1.08;
  }

  const pos = new Map<number, Vec3>();
  pos.set(scene.center.id, [0, 0, 0]);
  const placed: PlacedGroup[] = groups.map((g, i) => {
    const c = centres[i];
    const offs = ballOffsets(g.members.length);
    g.members.forEach((m, k) => pos.set(m.id, [c[0] + offs[k][0], c[1] + offs[k][1], c[2] + offs[k][2]]));
    return { key: g.key, at: c, r: radii[i] };
  });
  const extent = Math.max(CENTER_R, ...placed.map((p) => Math.hypot(...p.at) + p.r));
  return { pos, groups: placed, centerR: CENTER_R, extent };
}

/** A gentle upward arc between two points, as points along the way (for drawing a line). */
export function arc(a: Vec3, b: Vec3, lift: number, steps = 24): Vec3[] {
  const mid: Vec3 = [(a[0] + b[0]) / 2, Math.max(a[1], b[1]) + lift, (a[2] + b[2]) / 2];
  const out: Vec3[] = [];
  for (let i = 0; i <= steps; i++) {
    const t = i / steps;
    const u = 1 - t;
    out.push([
      u * u * a[0] + 2 * u * t * mid[0] + t * t * b[0],
      u * u * a[1] + 2 * u * t * mid[1] + t * t * b[1],
      u * u * a[2] + 2 * u * t * mid[2] + t * t * b[2],
    ]);
  }
  return out;
}

export function shortName(s: string, n = 22): string {
  return s.length > n ? s.slice(0, n - 1).trimEnd() + "…" : s;
}
