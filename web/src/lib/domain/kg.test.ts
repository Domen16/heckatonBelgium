import { describe, expect, it } from "vitest";
import type { KgSubgraph } from "@/lib/api/kg-models";
import { activeFilterCount, byHop, displayGroup, filterParams, readFilters, subgraphQuery, toCanvas } from "./kg";

const params = (q: string) => new URLSearchParams(q);

describe("Explore filters in the URL", () => {
  it("reads defaults from an empty URL", () => {
    const f = readFilters(params(""));
    expect(f).toMatchObject({ entity: null, hops: 1, types: [], status: ["confirmed", "verified"], minConfidence: 0, documents: false });
    expect(activeFilterCount(f)).toBe(0);
  });

  it("round-trips every filter", () => {
    const q = "entity=5&hops=3&types=tso,regulator&rels=REGULATED_BY&cc=BE,NL&since=2026-01-01&until=2026-12-31&status=confirmed,verified,inferred&conf=0.4&docs=1";
    const f = readFilters(params(q));
    expect(f).toEqual({
      entity: 5,
      hops: 3,
      types: ["tso", "regulator"],
      relations: ["REGULATED_BY"],
      countries: ["BE", "NL"],
      since: "2026-01-01",
      until: "2026-12-31",
      status: ["confirmed", "verified", "inferred"],
      minConfidence: 0.4,
      documents: true,
    });
    const back = new URLSearchParams(Object.entries(filterParams(f)).filter(([, v]) => v) as [string, string][]);
    expect(readFilters(back)).toEqual(f);
    expect(activeFilterCount(f)).toBe(7);
  });

  it("drops malformed values instead of sending them to the API", () => {
    const f = readFilters(params("entity=-3&hops=9&types=tso;drop&cc=belgium&since=yesterday&status=rejected&conf=7"));
    expect(f).toMatchObject({ entity: null, hops: 1, types: [], countries: [], since: null, status: ["confirmed", "verified"], minConfidence: 0 });
  });

  it("leaves defaults out of the URL", () => {
    expect(Object.values(filterParams(readFilters(params("entity=5")))).filter(Boolean)).toEqual(["5"]);
  });

  it("builds the subgraph query", () => {
    const q = subgraphQuery(readFilters(params("hops=2&cc=BE")), 7);
    expect(q).toMatchObject({ entity: 7, hops: 2, countries: "BE", types: null, status: "confirmed,verified", limit: 150 });
  });
});

describe("display groups", () => {
  it("keeps the 8 colours: each ontology type falls in one group", () => {
    expect(displayGroup("tso")).toBe("tso");
    expect(displayGroup("dso")).toBe("tso");
    expect(displayGroup("eu_institution")).toBe("regulator");
    expect(displayGroup("commodity")).toBe("product");
    expect(displayGroup("regulatory_document")).toBe("regulation");
    expect(displayGroup("country")).toBe("organisation");
    expect(displayGroup("something_new")).toBe("organisation");
  });
});

const sub: KgSubgraph = {
  centre: 1,
  hops: 2,
  nodes: [
    { id: 1, kind: "tso", name: "Elia", type: "tso", type_label: "TSO", family: "actor", canonical_key: "org:elia", country: "BE", lines: 9, hop: 0 },
    { id: 2, kind: "regulator", name: "CREG", type: "regulator", type_label: "Regulator", family: "actor", canonical_key: "org:creg", country: "BE", lines: 4, hop: 1 },
    { id: 3, kind: "organisation", name: "Belgium", type: "country", type_label: "Country", family: "place", canonical_key: "country:BE", country: "BE", lines: 2, hop: 2 },
  ],
  edges: [
    {
      id: 10, source: 2, target: 1, predicate: "decides_on", detail: null, quote: "CREG approves Elia's proposal", origin: "extracted",
      verdict: "supported", verdict_reason: null, verifier_model: "m", happened_at: null, published_at: "2026-11-02", learned_at: "2026-11-03",
      chunk_id: 1, change_id: null, citation: { publisher: "CREG", url: "https://creg.be/x", title: "x", label: "CREG: x" },
      relation_type: "REGULATED_BY", reads: { subject: 1, object: 2 }, status: "verified", confidence: 0.9,
    },
  ],
  inferred: [{ id: "inf:1:3", source: 1, target: 3, relation_type: "CO_MENTIONED", status: "inferred", confidence: 0.3, documents: [7, 8], note: "named together in 2 documents" }],
  document_evidence: [],
  documents: [],
  truncated: false,
  filters: { types: [], relations: [], countries: [], since: null, until: null, status: ["confirmed", "verified", "inferred"], min_confidence: 0 },
};

describe("subgraph on the canvas", () => {
  it("colours by type and dashes inferred links with negative ids", () => {
    const c = toCanvas(sub);
    expect(c.nodes.map((n) => n.kind)).toEqual(["tso", "regulator", "organisation"]);
    expect(c.edges).toHaveLength(2);
    const inf = c.edges.find((e) => e.predicate === "co_mentioned")!;
    expect(inf.id).toBeLessThan(0);
    expect(inf.quote).toBeNull();
    expect(c.edges.find((e) => e.id === 10)!.predicate).toBe("decides_on");
  });

  it("groups nodes by hop, centre first", () => {
    expect(byHop(sub.nodes).map(([h, ns]) => [h, ns.map((n) => n.name)])).toEqual([
      [0, ["Elia"]],
      [1, ["CREG"]],
      [2, ["Belgium"]],
    ]);
  });
});
