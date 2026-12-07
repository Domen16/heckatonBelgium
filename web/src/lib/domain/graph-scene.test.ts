import { describe, expect, it } from "vitest";
import type { GraphEdge, GraphNode, Neighbourhood } from "@/lib/api/models";
import { GROUPS, type GroupKey } from "@/components/graph/kinds";
import { agentWork, arc, ballOffsets, bubbleRadius, buildScene, clusterRadius, fibonacciSphere, layoutScene, matchNodes, shortName } from "./graph-scene";

const node = (id: number, kind: string, name: string, lines = 1): GraphNode => ({ id, kind, name, lines, country: null });
let eid = 0;
const edge = (source: number, target: number, extra: Partial<GraphEdge> = {}): GraphEdge => ({
  id: ++eid,
  source,
  target,
  predicate: "publishes",
  detail: null,
  quote: null,
  origin: "code",
  verdict: "by_code",
  verdict_reason: null,
  verifier_model: null,
  happened_at: null,
  published_at: null,
  learned_at: null,
  chunk_id: null,
  change_id: null,
  citation: { publisher: "x", url: null, title: null, label: "x" },
  ...extra,
});

function hood(): Neighbourhood {
  const nodes = [node(1, "tso", "Elia", 20), node(2, "event", "Imbalance price spike", 2), node(3, "product", "aFRR", 5), node(4, "regulation", "Règlement équilibrage")];
  for (let i = 0; i < 30; i++) nodes.push(node(100 + i, "document", `Doc ${i}`, i));
  const edges = [
    edge(1, 2, { change_id: 57 }),
    edge(2, 3, { change_id: 57, predicate: "about_product" }),
    edge(1, 4, { origin: "extracted", verdict: "supported", verifier_model: "m" }),
    edge(1, 4, { predicate: "applies_to", origin: "extracted", verdict: "supported", verifier_model: "m" }),
    ...nodes.slice(4).map((n) => edge(1, n.id)),
  ];
  return { center: 1, depth: 1, as_of: null, nodes, edges };
}

describe("buildScene", () => {
  it("groups bubbles by kind in display order, without the centre", () => {
    const s = buildScene(hood());
    expect(s.center.name).toBe("Elia");
    expect(s.groups.map((g) => g.key)).toEqual(["event", "product", "regulation", "document", "agent"]);
    expect(s.groups.flatMap((g) => g.members).some((m) => m.id === 1)).toBe(false);
  });

  it("caps a big group, most-connected first, but keeps bubbles asked for", () => {
    const docs = buildScene(hood(), { maxPerGroup: 5, keep: new Set([100]) }).groups.find((g) => g.key === "document")!;
    expect(docs.total).toBe(30);
    expect(docs.members.slice(0, 5).map((m) => m.name)).toEqual(["Doc 29", "Doc 28", "Doc 27", "Doc 26", "Doc 25"]);
    expect(docs.members.map((m) => m.id)).toContain(100);
    expect(docs.members).toHaveLength(6);
  });

  it("merges parallel lines into one link and marks links to the centre as primary", () => {
    const s = buildScene(hood());
    const reg = s.links.find((l) => l.key === "1-4")!;
    expect(reg.edges).toHaveLength(2);
    expect(reg.primary).toBe(true);
    expect(s.links.find((l) => l.key === "2-3")!.primary).toBe(false);
  });

  it("adds the agents from the lines' provenance, linked to the centre", () => {
    const s = buildScene(hood());
    const agents = s.groups.find((g) => g.key === "agent")!.members.map((m) => m.agent);
    expect(agents).toEqual(expect.arrayContaining(["graph", "verifier", "detector"]));
    expect(s.links.filter((l) => l.source < 0).every((l) => l.target === 1 && !l.primary)).toBe(true);
  });
});

describe("agentWork", () => {
  it("counts alerts, lines and checks", () => {
    const w = agentWork(hood().edges);
    expect(w.find((a) => a.agent === "detector")!.summary).toBe("raised 1 alert shown here");
    expect(w.find((a) => a.agent === "graph")!.summary).toBe("drew 34 lines (2 read from documents)");
    expect(w.find((a) => a.agent === "verifier")!.summary).toBe("checked 2 lines against the quote");
  });
  it("is empty without lines", () => expect(agentWork([])).toEqual([]));
});

describe("matchNodes", () => {
  it("matches every word, ignoring case and accents", () => {
    const s = buildScene(hood());
    expect([...matchNodes(s, "reglement")]).toEqual([4]);
    expect([...matchNodes(s, "price imbalance")]).toEqual([2]);
    expect(matchNodes(s, "  ").size).toBe(0);
  });
});

describe("layoutScene", () => {
  const all = new Set<GroupKey>(GROUPS.map((g) => g.key));
  const d = (a: number[], b: number[]) => Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]);
  it("never lets two clusters, or a cluster and the centre, overlap", () => {
    const p = layoutScene(buildScene(hood()), all);
    for (let i = 0; i < p.groups.length; i++) {
      const a = p.groups[i];
      expect(Math.hypot(...a.at)).toBeGreaterThanOrEqual(a.r + p.centerR);
      for (const b of p.groups.slice(i + 1)) expect(d(a.at, b.at)).toBeGreaterThan(a.r + b.r);
    }
  });
  it("keeps every bubble inside its cluster and apart from the others", () => {
    const s = buildScene(hood());
    const p = layoutScene(s, all);
    for (const g of s.groups) {
      const pg = p.groups.find((x) => x.key === g.key)!;
      const pts = g.members.map((m) => p.pos.get(m.id)!);
      for (const pt of pts) expect(d(pt, pg.at) + bubbleRadius(99)).toBeLessThanOrEqual(pg.r + 1e-9);
      for (let i = 0; i < pts.length; i++) for (let j = i + 1; j < pts.length; j++) expect(d(pts[i], pts[j])).toBeGreaterThan(2 * bubbleRadius(99));
    }
  });
  it("uses all three dimensions", () => {
    const p = layoutScene(buildScene(hood()), all);
    expect(new Set(p.groups.map((g) => Math.sign(Math.round(g.at[1] * 10)))).size).toBeGreaterThan(1);
  });
  it("leaves hidden layers out", () => {
    const p = layoutScene(buildScene(hood()), new Set<GroupKey>(["event"]));
    expect(p.groups.map((g) => g.key)).toEqual(["event"]);
    expect(p.pos.has(100)).toBe(false);
  });
});

describe("sphere packing", () => {
  const d = (a: number[], b: number[]) => Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]);
  it("spreads directions over the unit sphere", () => {
    for (const v of fibonacciSphere(20)) expect(Math.hypot(...v)).toBeCloseTo(1);
  });
  it("packs up to 40 bubbles without two closer than 2", () => {
    for (const n of [1, 2, 5, 13, 16, 40]) {
      const o = ballOffsets(n);
      expect(o).toHaveLength(n);
      for (let i = 0; i < n; i++) for (let j = i + 1; j < n; j++) expect(d(o[i], o[j])).toBeGreaterThan(1.75);
    }
  });
  it("grows clusters with their bubbles", () => expect(clusterRadius(16)).toBeGreaterThan(clusterRadius(1)));
});

describe("helpers", () => {
  it("arcs from a to b, lifted in the middle", () => {
    const pts = arc([0, 0, 0], [10, 0, 0], 2, 4);
    expect(pts[0]).toEqual([0, 0, 0]);
    expect(pts[4]).toEqual([10, 0, 0]);
    expect(pts[2][1]).toBeCloseTo(1);
  });
  it("shortens long names", () => {
    expect(shortName("Imbalance price spike: peak 780.8", 12)).toBe("Imbalance p…");
    expect(shortName("ACER")).toBe("ACER");
  });
});
