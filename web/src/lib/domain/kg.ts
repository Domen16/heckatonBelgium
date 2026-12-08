/**
 * Knowledge graph exploration (graph page, Explore tab) and entity pages: pure functions, no I/O.
 *
 *  - filters <-> URL: the Explore tab keeps every filter in the URL, so a view can be shared and the back button works
 *  - type -> display group: the ontology has 25 types; the graph keeps its 8 validated colours (kinds.ts), so each type
 *    is drawn in the colour of its nearest group and named exactly in labels and panels
 *  - subgraph -> canvas: verified and confirmed lines drawn solid, inferred co-mentions dashed (never mixed up)
 */
import type { GroupKey } from "@/components/graph/kinds";
import type { GraphEdge, GraphNode } from "@/lib/api/models";
import type { KgSubgraph, RelationStatus } from "@/lib/api/kg-models";

export interface ExploreFilters {
  entity: number | null;
  hops: 1 | 2 | 3;
  types: string[];
  relations: string[];
  countries: string[];
  since: string | null;
  until: string | null;
  status: RelationStatus[];
  minConfidence: number;
  documents: boolean;
}

export const DEFAULT_STATUS: RelationStatus[] = ["confirmed", "verified"];
const DATE = /^\d{4}-\d{2}-\d{2}$/;
const list = (v: string | null | undefined) =>
  (v ?? "")
    .split(",")
    .map((s) => s.trim())
    .filter(Boolean);

type Params = { get(name: string): string | null };

/** Reads the Explore filters from the URL; anything malformed falls back to the default. */
export function readFilters(p: Params): ExploreFilters {
  const hops = Number(p.get("hops"));
  const entity = Number(p.get("entity"));
  const status = list(p.get("status")).filter((s): s is RelationStatus => ["confirmed", "verified", "inferred"].includes(s));
  const conf = Number(p.get("conf"));
  const date = (k: string) => {
    const v = p.get(k);
    return v && DATE.test(v) ? v : null;
  };
  return {
    entity: Number.isInteger(entity) && entity > 0 ? entity : null,
    hops: hops === 2 || hops === 3 ? hops : 1,
    types: list(p.get("types")).filter((t) => /^[a-z_]+$/.test(t)),
    relations: list(p.get("rels")).filter((t) => /^[A-Z_]+$/.test(t)),
    countries: list(p.get("cc")).filter((t) => /^[A-Z]{2}$/.test(t)),
    since: date("since"),
    until: date("until"),
    status: status.length ? status : DEFAULT_STATUS,
    minConfidence: conf > 0 && conf <= 1 ? conf : 0,
    documents: p.get("docs") === "1",
  };
}

/** The URL params for a set of filters (defaults left out, so URLs stay short). */
export function filterParams(f: ExploreFilters): Record<string, string | null> {
  const same = f.status.length === DEFAULT_STATUS.length && DEFAULT_STATUS.every((s) => f.status.includes(s));
  return {
    entity: f.entity ? String(f.entity) : null,
    hops: f.hops > 1 ? String(f.hops) : null,
    types: f.types.length ? f.types.join(",") : null,
    rels: f.relations.length ? f.relations.join(",") : null,
    cc: f.countries.length ? f.countries.join(",") : null,
    since: f.since,
    until: f.until,
    status: same ? null : f.status.join(","),
    conf: f.minConfidence > 0 ? String(f.minConfidence) : null,
    docs: f.documents ? "1" : null,
  };
}

/** The query of GET /kg/subgraph for these filters. */
export function subgraphQuery(f: ExploreFilters, entity: number) {
  return {
    entity,
    hops: f.hops,
    types: f.types.length ? f.types.join(",") : null,
    relations: f.relations.length ? f.relations.join(",") : null,
    countries: f.countries.length ? f.countries.join(",") : null,
    since: f.since,
    until: f.until,
    status: f.status.join(","),
    min_confidence: f.minConfidence,
    include_documents: f.documents,
    limit: 150,
  };
}

/** How many filters narrow the view (for the "Filters (3)" badge). */
export function activeFilterCount(f: ExploreFilters): number {
  return (
    (f.types.length ? 1 : 0) +
    (f.relations.length ? 1 : 0) +
    (f.countries.length ? 1 : 0) +
    (f.since || f.until ? 1 : 0) +
    (f.minConfidence > 0 ? 1 : 0) +
    (f.status.join() !== DEFAULT_STATUS.join() ? 1 : 0) +
    (f.documents ? 1 : 0)
  );
}

const GROUP_OF: Record<string, GroupKey> = {
  event: "event",
  risk: "event",
  opportunity: "event",
  regulator: "regulator",
  eu_institution: "regulator",
  government_body: "regulator",
  tso: "tso",
  dso: "tso",
  market_operator: "tso",
  market: "product",
  market_product: "product",
  commodity: "product",
  regulation: "regulation",
  regulatory_document: "regulation",
  document: "document",
  topic: "document",
};

/** The colour group of an ontology type: actors, places, technologies and projects share the organisation blue. */
export function displayGroup(type: string): GroupKey {
  return GROUP_OF[type] ?? "organisation";
}

export const STATUS_INFO: Record<RelationStatus, { label: string; help: string }> = {
  confirmed: { label: "Confirmed", help: "Written by code from the source's own data (who published it, what the text names)." },
  verified: {
    label: "Verified",
    help: "Proposed by the extraction model; the quote was found in the source by code and a second model judged it supported.",
  },
  inferred: {
    label: "Inferred",
    help: "No source states it: the two are named together in several documents. A lead, not a fact.",
  },
  unverified: { label: "Unverified", help: "The verifier judged it only partly supported. Hidden from the graph." },
  rejected: { label: "Rejected", help: "Refused by the quote check or the verifier. Kept for the audit only." },
};

/** Negative ids for inferred edges so they never collide with stored line ids. */
export const inferredId = (i: number) => -(i + 1);

/**
 * The subgraph as the 2D canvas draws it: nodes coloured by display group, verified lines solid, inferred co-mentions
 * as dashed 'co_mentioned' lines (GraphCanvas dashes them).
 */
export function toCanvas(g: KgSubgraph): { nodes: GraphNode[]; edges: GraphEdge[] } {
  const nodes: GraphNode[] = g.nodes.map((n) => ({
    id: n.id,
    kind: displayGroup(n.type),
    name: n.name,
    country: n.country,
    lines: n.lines,
    alert: n.alert ?? null,
  }));
  const edges: GraphEdge[] = [
    ...g.edges,
    ...g.inferred.map((x, i) => ({
      id: inferredId(i),
      source: x.source,
      target: x.target,
      predicate: "co_mentioned",
      detail: x.note,
      quote: null,
      origin: "inferred",
      verdict: "inferred",
      verdict_reason: x.note,
      verifier_model: null,
      happened_at: null,
      published_at: null,
      learned_at: null,
      chunk_id: null,
      change_id: null,
      citation: { publisher: "", url: null, title: null, label: x.note },
    })),
    // reached only through a shared document: a dashed line so nothing floats unexplained
    ...g.document_evidence
      .filter((d) => !g.edges.some((e) => (e.source === d.from && e.target === d.entity) || (e.source === d.entity && e.target === d.from)))
      .map((d, i) => ({
        id: viaDocId(i),
        source: d.from,
        target: d.entity,
        predicate: "mentions",
        detail: `named in the same document (${d.documents.length})`,
        quote: null,
        origin: "document",
        verdict: "by_code",
        verdict_reason: null,
        verifier_model: null,
        happened_at: null,
        published_at: null,
        learned_at: null,
        chunk_id: null,
        change_id: null,
        citation: { publisher: "", url: null, title: null, label: "same document" },
      })),
  ];
  return { nodes, edges };
}

/** Canvas ids of "named in the same document" lines: far below the inferred ids. */
export const VIA_DOC_BASE = -1_000_000;
export const viaDocId = (i: number) => VIA_DOC_BASE - i;

/** "PUBLISHED_BY" -> "published by". */
export const relationLabel = (k: string) => k.toLowerCase().replace(/_/g, " ");

/** Nodes grouped by their distance from the centre (the list view and phones). */
export function byHop<T extends { hop: number | null }>(nodes: T[]): [number, T[]][] {
  const m = new Map<number, T[]>();
  for (const n of nodes) {
    const h = n.hop ?? 99;
    m.set(h, [...(m.get(h) ?? []), n]);
  }
  return [...m.entries()].sort((a, b) => a[0] - b[0]);
}

/** A metric key as a heading: "price_trend" -> "Price trend". */
export const metricTitle = (k: string) => k.charAt(0).toUpperCase() + k.slice(1).replace(/_/g, " ");
