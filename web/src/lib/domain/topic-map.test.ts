import { describe, expect, it } from "vitest";
import type { GraphMap, GraphPath, MapNode } from "@/lib/api/models";
import real from "./__fixtures__/graph-map.json";
import { bridgeTopic, layoutTopicMap, linkLabel, linksOf, matchMap, pathQuestion } from "./topic-map";

const node = (id: number, topic: string, topics: [string, number][], extra: Partial<MapNode> = {}): MapNode => ({
  id,
  kind: "organisation",
  name: `N${id}`,
  country: null,
  lines: 1,
  topic,
  topic_inferred: false,
  topics: topics.map(([key, weight]) => ({ key, weight })),
  latest: null,
  alert: null,
  ...extra,
});

const small: GraphMap = {
  topics: [
    { key: "crm", name: "CRM", count: 3 },
    { key: "hydrogen", name: "Hydrogen", count: 2 },
    { key: "other", name: "Other", count: 1 },
  ],
  nodes: [
    node(1, "crm", [["crm", 10]], { lines: 9, name: "CREG" }),
    node(2, "crm", [["crm", 4], ["hydrogen", 3]], { name: "Fluxys" }),
    node(3, "crm", [["crm", 2]], { topic_inferred: true }),
    node(4, "hydrogen", [["hydrogen", 5]]),
    node(5, "hydrogen", [["hydrogen", 1]], { latest: "2026-12-01T00:00:00Z" }),
    node(6, "other", []),
  ],
  links: [
    { source: 1, target: 2, kind: "fact", weight: 2, predicates: ["consults_on"], documents: 0, latest: null },
    { source: 1, target: 3, kind: "shared_documents", weight: 3, predicates: [], documents: 3, latest: null },
    { source: 2, target: 4, kind: "fact", weight: 1, predicates: ["applies_to", "concerns"], documents: 2, latest: null },
  ],
  documents_folded: 10,
  rules: { min_shared_documents: 2, max_document_size: 40 },
};

const d = (a: number[], b: number[]) => Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]);

describe("topic map", () => {
  it("a strong second subject makes a bridge; an inferred cluster never does", () => {
    const keys = new Set(["crm", "hydrogen"]);
    expect(bridgeTopic(small.nodes[1], keys)).toBe("hydrogen");
    expect(bridgeTopic(small.nodes[0], keys)).toBeNull();
    expect(bridgeTopic({ ...small.nodes[1], topic_inferred: true }, keys)).toBeNull();
  });

  it("places every entity, bridges between their two clusters", () => {
    const l = layoutTopicMap(small);
    expect(l.pos.size).toBe(small.nodes.length);
    expect(l.bridges.get(2)).toBe("hydrogen");
    const crm = l.clusters.find((c) => c.key === "crm")!;
    const h2 = l.clusters.find((c) => c.key === "hydrogen")!;
    const p = l.pos.get(2)!;
    // nearer its own cluster than the other, and outside both cores
    expect(d(p, crm.at)).toBeLessThan(d(p, h2.at));
    expect(d(p, crm.at)).toBeGreaterThan(crm.r * 0.5);
    expect(h2.latest).toBe("2026-12-01T00:00:00Z");
    expect(crm.top[0].name).toBe("CREG");
  });

  it("keeps the real clusters apart (no two touch)", () => {
    const l = layoutTopicMap(real as GraphMap);
    expect(l.pos.size).toBe((real as GraphMap).nodes.length);
    for (let i = 0; i < l.clusters.length; i++)
      for (let j = i + 1; j < l.clusters.length; j++) {
        const a = l.clusters[i];
        const b = l.clusters[j];
        expect(d(a.at, b.at)).toBeGreaterThan(a.r + b.r);
      }
  });

  it("lists links facts first and says what they are", () => {
    const byId = new Map(small.nodes.map((n) => [n.id, n]));
    const ls = linksOf(small, 1, byId);
    expect(ls.map((x) => x.other.id)).toEqual([2, 3]);
    expect(linkLabel(ls[1].link)).toBe("named together in 3 documents");
    expect(linkLabel(small.links[2])).toBe("applies to, concerns · 2 shared documents");
  });

  it("finds entities by every word", () => {
    expect([...matchMap(small, "cre")]).toEqual([1]);
    expect(matchMap(small, " ").size).toBe(0);
  });

  it("writes an Ask question within the limit, oldest fact first", () => {
    const line = (id: number, date: string) => ({
      id, source: 1, target: 2, predicate: "consults_on", detail: null, quote: "q", origin: "o", verdict: "supported",
      verdict_reason: null, verifier_model: null, happened_at: date, published_at: null, learned_at: null, chunk_id: null,
      change_id: null, citation: { publisher: "CREG", url: null, title: null, label: "CREG" }, subject: "CREG", object: "Fluxys",
    });
    const p: GraphPath = {
      from: { id: 1, kind: "regulator", name: "CREG", country: "BE" },
      to: { id: 2, kind: "organisation", name: "Fluxys", country: "BE" },
      found: true,
      nodes: [],
      hops: [],
      timeline: Array.from({ length: 80 }, (_, i) => line(i, `2026-01-${String((i % 28) + 1).padStart(2, "0")}`)),
    };
    const q = pathQuestion(p);
    expect(q.length).toBeLessThanOrEqual(500);
    expect(q).toContain("How are CREG and Fluxys connected?");
    expect(q).toContain("- 2026-01-01: CREG consults on Fluxys");
    expect(q.match(/2026-01-01: CREG consults on Fluxys/g)).toHaveLength(1);
  });
});
