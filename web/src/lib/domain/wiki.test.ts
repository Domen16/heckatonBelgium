import { describe, expect, it } from "vitest";
import type { EntityDetail, GraphEdge } from "@/lib/api/models";
import { buildArticle, buildLead, buildRefs, buildSections, timelineFromCompany } from "./wiki";

let eid = 0;
const edge = (source: number, target: number, extra: Partial<GraphEdge> = {}): GraphEdge => ({
  id: ++eid,
  source,
  target,
  predicate: "publishes",
  detail: null,
  quote: null,
  origin: "extracted",
  verdict: "supported",
  verdict_reason: null,
  verifier_model: "m",
  happened_at: null,
  published_at: null,
  learned_at: null,
  chunk_id: null,
  change_id: null,
  citation: { publisher: "CREG", url: "https://creg.be/a", title: "Decision A", label: "CREG: Decision A" },
  ...extra,
});

const detail = (lines: GraphEdge[]): EntityDetail => ({
  id: 1,
  kind: "regulator",
  name: "CREG",
  country: "BE",
  description: null,
  created_by: null,
  merged_from_request: null,
  aliases: ["CREG"],
  merges: [],
  neighbours: [
    { id: 1, kind: "regulator", name: "CREG" },
    { id: 2, kind: "tso", name: "Elia" },
    { id: 3, kind: "product", name: "aFRR" },
    { id: 4, kind: "product", name: "mFRR" },
  ],
  lines,
  rejected_lines: 0,
});

describe("buildRefs", () => {
  it("numbers each document once and collects its quotes", () => {
    const b = { url: "https://creg.be/b", title: "B", label: "B", publisher: "CREG" };
    const e1 = edge(1, 2, { quote: "q1" });
    const e2 = edge(1, 3, { quote: "q2" });
    const e3 = edge(1, 4, { citation: b, quote: "q3" });
    const e4 = edge(1, 2, { quote: "q1" });
    const { refs, refOf } = buildRefs([e1, e2, e3, e4]);
    expect(refs.map((r) => r.n)).toEqual([1, 2]);
    expect(refs[0].quotes).toEqual(["q1", "q2"]);
    expect([refOf(e1), refOf(e3), refOf(e4)]).toEqual([1, 2, 1]);
  });
});

describe("buildSections", () => {
  it("groups by predicate in a fixed order, newest first, unknown predicates last", () => {
    const lines = [
      edge(1, 3, { predicate: "applies_to", published_at: "2026-01-01" }),
      edge(1, 2, { predicate: "fines", published_at: "2026-03-01" }),
      edge(1, 4, { predicate: "applies_to", published_at: "2026-05-01" }),
      edge(1, 2, { predicate: "sues" }),
    ];
    const s = buildSections(lines, () => 1);
    expect(s.map((x) => x.key)).toEqual(["enforcement", "scope", "other"]);
    expect(s[1].facts.map((f) => f.edge.published_at)).toEqual(["2026-05-01", "2026-01-01"]);
  });
});

describe("buildLead", () => {
  it("states only counts from the data", () => {
    const d = detail([edge(1, 2), edge(1, 3)]);
    expect(buildLead(d, 1)).toBe(
      "CREG is a regulator in BE tracked in the knowledge graph. It has 2 verified facts from 1 source. It is linked to 2 markets and 1 TSO.",
    );
  });
  it("says so when there is nothing verified", () => {
    expect(buildLead(detail([]), 0)).toMatch(/No verified fact about it yet\.$/);
    // the ontology type wins over the stored kind; a country is not "in" itself
    expect(buildLead({ ...detail([]), name: "Belgium", country: "BE" }, 0, "Country")).toMatch(/^Belgium is a country tracked/);
    expect(buildLead(detail([]), 0, "Media or publication platform")).toMatch(/ is a media or publication platform/);
  });
});

describe("buildArticle", () => {
  it("builds the timeline from dated non-mention lines, oldest first", () => {
    const d = detail([
      edge(1, 2, { predicate: "approves", happened_at: "2026-06-02T00:00:00Z" }),
      edge(1, 3, { predicate: "mentions", published_at: "2026-01-01" }),
      edge(1, 4, { predicate: "fines", published_at: "2026-02-01" }),
    ]);
    const a = buildArticle(d);
    expect(a.timeline.map((t) => [t.date, t.text])).toEqual([
      ["2026-02-01", "CREG fines mFRR"],
      ["2026-06-02", "CREG approves Elia"],
    ]);
    expect(a.related.map((r) => r.key)).toEqual(["tso", "product"]);
  });

  it("links company timeline items to a reference by URL", () => {
    const t = timelineFromCompany(
      [
        { date: "2026-04-01", type: "position", topic_key: null, stance: "for", text: "Supports X", quote: null, publisher: "CREG", title: null, url: "https://creg.be/a", ref: "position:1" },
        { date: null, type: "alert", topic_key: null, stance: null, text: "undated", quote: null, publisher: null, title: null, url: null, ref: "change:1" },
      ],
      buildRefs([edge(1, 2)]).refs,
    );
    expect(t).toEqual([{ date: "2026-04-01", text: "Supports X", kind: "position", ref: 1, url: "https://creg.be/a", publisher: "CREG" }]);
  });
});
