/**
 * The topic map: every entity of the knowledge graph grouped into one cluster per subject, the clusters
 * spread apart in 3D, related subjects placed side by side, entities that belong to two subjects floating
 * between them. Plain data and maths, so it is tested without a browser.
 */
import type { GraphMap, GraphPath, MapLink, MapNode, MapTopic } from "@/lib/api/models";
import { ballOffsets, clusterRadius, fibonacciSphere, type Vec3 } from "@/lib/domain/graph-scene";
import { predicateLabel } from "@/components/graph/kinds";

/** Clear space between two clusters. */
const GAP = 16;
/** A second subject this strong (share of the first) makes an entity a bridge between two clusters. */
const BRIDGE_SHARE = 0.5;

export interface MapCluster {
  key: string;
  name: string;
  at: Vec3;
  r: number;
  count: number;
  /** entities per kind, biggest first */
  kinds: { kind: string; count: number }[];
  /** most-connected members, for the label */
  top: MapNode[];
  latest: string | null;
}

export interface MapLayout {
  pos: Map<number, Vec3>;
  clusters: MapCluster[];
  /** entity id -> the second cluster it leans towards */
  bridges: Map<number, string>;
  extent: number;
}

const dist = (a: Vec3, b: Vec3) => Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]);
const later = (a: string | null, b: string | null) => (!a ? b : !b ? a : a > b ? a : b);

/** Links between clusters, as a symmetric count: how related two subjects are. */
export function clusterAffinity(map: GraphMap): Map<string, Map<string, number>> {
  const topic = new Map(map.nodes.map((n) => [n.id, n.topic]));
  const out = new Map<string, Map<string, number>>();
  const add = (a: string, b: string, w: number) => {
    if (!out.has(a)) out.set(a, new Map());
    out.get(a)!.set(b, (out.get(a)!.get(b) ?? 0) + w);
  };
  for (const l of map.links) {
    const a = topic.get(l.source);
    const b = topic.get(l.target);
    if (!a || !b || a === b) continue;
    add(a, b, 1);
    add(b, a, 1);
  }
  return out;
}

/** The strongest second subject of an entity, if it is strong enough to call it a bridge. */
export function bridgeTopic(n: MapNode, clusters: ReadonlySet<string>): string | null {
  const own = n.topics.filter((t) => t.key !== "other" && clusters.has(t.key));
  const first = own.find((t) => t.key === n.topic);
  const second = own.find((t) => t.key !== n.topic);
  if (!first || !second || n.topic_inferred) return null;
  return second.weight >= first.weight * BRIDGE_SHARE ? second.key : null;
}

export function layoutTopicMap(map: GraphMap): MapLayout {
  const topics: MapTopic[] = map.topics.filter((t) => t.count > 0);
  const members = new Map<string, MapNode[]>(topics.map((t) => [t.key, []]));
  for (const n of map.nodes) members.get(n.topic)?.push(n);
  for (const list of members.values()) list.sort((a, b) => b.lines - a.lines || a.name.localeCompare(b.name));
  const radii = new Map(topics.map((t) => [t.key, clusterRadius(members.get(t.key)!.length)]));

  // directions on a sphere, flattened in depth so clusters don't hide behind one another
  const dirs = fibonacciSphere(Math.max(topics.length, 2)).map(([x, y, z]) => {
    const v: Vec3 = [x, y * 0.75, z * 0.5];
    const l = Math.hypot(...v) || 1;
    return [v[0] / l, v[1] / l, v[2] / l] as Vec3;
  });
  // greedy: the biggest subject first, then each next one goes to the free direction closest to the
  // subjects it shares the most links with, so related clusters end up side by side
  const aff = clusterAffinity(map);
  const order = [...topics].sort((a, b) => (a.key === "other" ? 1 : b.key === "other" ? -1 : b.count - a.count));
  const dirOf = new Map<string, Vec3>();
  const free = [...dirs];
  const placedKeys: string[] = [];
  while (order.length) {
    // next: the unplaced subject most linked to the placed ones (the biggest when none is linked yet)
    let idx = 0;
    let best = -1;
    order.forEach((t, i) => {
      const s = placedKeys.reduce((acc, k) => acc + (aff.get(t.key)?.get(k) ?? 0), 0);
      if (s > best) {
        best = s;
        idx = i;
      }
    });
    const t = order.splice(idx, 1)[0];
    let pick = 0;
    if (placedKeys.length) {
      let score = Infinity;
      free.forEach((d, i) => {
        let s = 0;
        for (const k of placedKeys) s += (aff.get(t.key)?.get(k) ?? 0) * dist(d, dirOf.get(k)!);
        // unrelated subjects: keep away from the crowd a little
        s -= 0.01 * Math.min(...placedKeys.map((k) => dist(d, dirOf.get(k)!)));
        if (s < score) {
          score = s;
          pick = i;
        }
      });
    }
    dirOf.set(t.key, free.splice(pick, 1)[0]);
    placedKeys.push(t.key);
  }

  // push the shell out until no two clusters (plus the gap) touch
  let R = Math.max(...radii.values()) * 1.2 + GAP;
  let centres = new Map<string, Vec3>();
  for (let tries = 0; tries < 80; tries++) {
    centres = new Map(topics.map((t) => [t.key, dirOf.get(t.key)!.map((c) => c * R) as Vec3]));
    let ok = true;
    for (let i = 0; i < topics.length && ok; i++)
      for (let j = i + 1; j < topics.length; j++) {
        const a = topics[i].key;
        const b = topics[j].key;
        if (dist(centres.get(a)!, centres.get(b)!) < radii.get(a)! + radii.get(b)! + GAP) {
          ok = false;
          break;
        }
      }
    if (ok) break;
    R *= 1.07;
  }

  const keys = new Set(topics.map((t) => t.key));
  const pos = new Map<number, Vec3>();
  const bridges = new Map<number, string>();
  const clusters: MapCluster[] = topics.map((t) => {
    const c = centres.get(t.key)!;
    const list = members.get(t.key)!;
    const stay = list.filter((n) => !bridgeTopic(n, keys));
    const offs = ballOffsets(stay.length);
    stay.forEach((n, k) => pos.set(n.id, [c[0] + offs[k][0], c[1] + offs[k][1], c[2] + offs[k][2]]));
    const kinds = new Map<string, number>();
    let latest: string | null = null;
    for (const n of list) {
      kinds.set(n.kind, (kinds.get(n.kind) ?? 0) + 1);
      latest = later(latest, n.latest);
    }
    return {
      key: t.key,
      name: t.name,
      at: c,
      r: radii.get(t.key)!,
      count: list.length,
      kinds: [...kinds].map(([kind, count]) => ({ kind, count })).sort((a, b) => b.count - a.count),
      top: list.slice(0, 3),
      latest,
    };
  });

  // bridges: on the line between their two clusters, a little nearer their own, fanned out so they don't stack
  const fan = new Map<string, number>();
  for (const n of map.nodes) {
    const other = bridgeTopic(n, keys);
    if (!other) continue;
    const a = centres.get(n.topic)!;
    const b = centres.get(other)!;
    const pairKey = [n.topic, other].sort().join("|");
    const k = fan.get(pairKey) ?? 0;
    fan.set(pairKey, k + 1);
    const t = 0.38 + ((k % 3) - 1) * 0.06;
    const spread = (Math.floor(k / 3) + 1) * 1.6 * (k % 2 ? 1 : -1);
    pos.set(n.id, [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t + spread, a[2] + (b[2] - a[2]) * t + spread * 0.5]);
    bridges.set(n.id, other);
  }

  const extent = Math.max(10, ...clusters.map((c) => Math.hypot(...c.at) + c.r));
  return { pos, clusters, bridges, extent };
}

/** Links of one entity, strongest first, with the entity at the other end. */
export function linksOf(map: GraphMap, id: number, byId: Map<number, MapNode>): { link: MapLink; other: MapNode }[] {
  return map.links
    .filter((l) => l.source === id || l.target === id)
    .map((link) => ({ link, other: byId.get(link.source === id ? link.target : link.source)! }))
    .filter((x) => x.other)
    .sort((a, b) => (a.link.kind === b.link.kind ? b.link.weight - a.link.weight : a.link.kind === "fact" ? -1 : 1));
}

/** How a link reads in a list: "consults on, concerns" or "named together in 3 documents". */
export function linkLabel(l: MapLink): string {
  if (l.kind === "shared_documents") return `named together in ${l.documents} documents`;
  const p = l.predicates.map(predicateLabel).join(", ");
  return l.documents ? `${p} · ${l.documents} shared document${l.documents === 1 ? "" : "s"}` : p;
}

/** Entities whose name contains every word of the query. */
export function matchMap(map: GraphMap, q: string): Set<number> {
  const words = q.toLowerCase().split(/\s+/).filter((w) => w.length > 1);
  if (!words.length) return new Set();
  return new Set(map.nodes.filter((n) => words.every((w) => n.name.toLowerCase().includes(w))).map((n) => n.id));
}

const day = (s: string | null) => (s ? s.slice(0, 10) : "undated");

/**
 * The question "Explain with AI" puts in Ask: the two ends and the verified chain, oldest first,
 * short enough for the question box. Ask finds and cites the sources itself; nothing is sent until the user asks.
 */
export function pathQuestion(p: GraphPath, max = 500): string {
  const head = `How are ${p.from.name} and ${p.to.name} connected? Explain in date order and why it matters.`;
  // the same fact quoted from several documents is said once
  const facts = [
    ...new Set(p.timeline.map((e) => `${day(e.happened_at ?? e.published_at)}: ${e.subject} ${predicateLabel(e.predicate)} ${e.object}`)),
  ];
  let q = `${head} Verified facts:`;
  for (const f of facts) {
    const next = `${q}\n- ${f}`;
    if (next.length > max) break;
    q = next;
  }
  return q;
}
