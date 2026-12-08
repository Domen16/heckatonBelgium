/**
 * Turns one knowledge-graph bubble (GET /graph/entity/{id}) into a wiki article: a lead written by code
 * (no language model, so nothing to verify), fact sections grouped by what the line says, a dated timeline,
 * related entities by kind, and numbered references (one per source document, with every quote taken from it).
 */
import type { CompanyTimelineItem, EntityDetail, GraphEdge } from "@/lib/api/models";
import { GROUPS, groupStyle, type GroupKey } from "@/components/graph/kinds";

export interface WikiRef {
  n: number;
  key: string;
  publisher: string;
  title: string | null;
  label: string;
  url: string | null;
  published_at: string | null;
  quotes: string[];
}

export interface WikiFact {
  edge: GraphEdge;
  ref: number;
}

export interface WikiSection {
  key: string;
  title: string;
  facts: WikiFact[];
}

export interface WikiTimelineEntry {
  date: string;
  text: string;
  kind: "fact" | "alert" | "outage" | "position" | "statement";
  ref: number | null;
  url: string | null;
  publisher: string | null;
}

export interface Article {
  lead: string;
  sections: WikiSection[];
  timeline: WikiTimelineEntry[];
  related: { key: GroupKey; label: string; items: { id: number; kind: string; name: string }[] }[];
  refs: WikiRef[];
}

/** Section order and titles. A predicate not listed here lands in "Other facts". */
const SECTIONS: { key: string; title: string; predicates: string[] }[] = [
  { key: "decisions", title: "Decisions and approvals", predicates: ["decides_on", "approves"] },
  { key: "enforcement", title: "Enforcement", predicates: ["fines"] },
  { key: "consultations", title: "Consultations", predicates: ["consults_on"] },
  { key: "scope", title: "Scope and markets", predicates: ["applies_to", "concerns", "about_product"] },
  { key: "publications", title: "Publications", predicates: ["publishes"] },
  { key: "mentions", title: "Mentioned in", predicates: ["mentions"] },
];

/** One reference per source document; the same document cited twice keeps its first number. */
export function refKey(e: GraphEdge): string {
  return e.citation.url ?? `${e.citation.publisher}|${e.citation.title ?? e.citation.label}`;
}

export function buildRefs(edges: GraphEdge[]): { refs: WikiRef[]; refOf: (e: GraphEdge) => number } {
  const byKey = new Map<string, WikiRef>();
  for (const e of edges) {
    const k = refKey(e);
    let r = byKey.get(k);
    if (!r) {
      r = {
        n: byKey.size + 1,
        key: k,
        publisher: e.citation.publisher,
        title: e.citation.title,
        label: e.citation.label,
        url: e.citation.url,
        published_at: e.published_at,
        quotes: [],
      };
      byKey.set(k, r);
    }
    if (e.quote && !r.quotes.includes(e.quote)) r.quotes.push(e.quote);
    if (!r.published_at && e.published_at) r.published_at = e.published_at;
  }
  return { refs: [...byKey.values()], refOf: (e) => byKey.get(refKey(e))?.n ?? 0 };
}

const edgeDate = (e: GraphEdge) => e.happened_at ?? e.published_at ?? null;

/** Newest first; undated lines last. */
function byDateDesc(a: WikiFact, b: WikiFact): number {
  const da = edgeDate(a.edge) ?? "";
  const db = edgeDate(b.edge) ?? "";
  return db.localeCompare(da) || a.edge.id - b.edge.id;
}

export function buildSections(edges: GraphEdge[], refOf: (e: GraphEdge) => number): WikiSection[] {
  const known = new Set(SECTIONS.flatMap((s) => s.predicates));
  const out: WikiSection[] = SECTIONS.map((s) => ({
    key: s.key,
    title: s.title,
    facts: edges.filter((e) => s.predicates.includes(e.predicate)).map((edge) => ({ edge, ref: refOf(edge) })),
  }));
  out.push({
    key: "other",
    title: "Other facts",
    facts: edges.filter((e) => !known.has(e.predicate)).map((edge) => ({ edge, ref: refOf(edge) })),
  });
  return out.filter((s) => s.facts.length).map((s) => ({ ...s, facts: [...s.facts].sort(byDateDesc) }));
}

export function buildRelated(d: EntityDetail): Article["related"] {
  const others = d.neighbours.filter((n) => n.id !== d.id);
  return GROUPS.map((g) => ({
    key: g.key,
    label: g.label,
    items: others.filter((n) => groupStyle(n.kind).key === g.key).sort((a, b) => a.name.localeCompare(b.name)),
  })).filter((g) => g.items.length);
}

/** Dated graph lines (not plain mentions), oldest first. */
export function timelineFromEdges(edges: GraphEdge[], refOf: (e: GraphEdge) => number, name: (id: number) => string): WikiTimelineEntry[] {
  return edges
    .filter((e) => e.predicate !== "mentions" && edgeDate(e))
    .map((e) => ({
      date: edgeDate(e)!.slice(0, 10),
      text: factText(e, name),
      kind: "fact" as const,
      ref: refOf(e),
      url: e.citation.url,
      publisher: e.citation.publisher,
    }))
    .sort((a, b) => a.date.localeCompare(b.date));
}

/** The company timeline from the API (positions, statements, facts, alerts, outages), oldest first. */
export function timelineFromCompany(items: CompanyTimelineItem[], refs: WikiRef[]): WikiTimelineEntry[] {
  const byUrl = new Map(refs.filter((r) => r.url).map((r) => [r.url!, r.n]));
  return items
    .filter((i) => i.date)
    .map((i) => ({
      date: i.date!.slice(0, 10),
      text: i.text,
      kind: (["fact", "alert", "outage", "position", "statement"].includes(i.type) ? i.type : "fact") as WikiTimelineEntry["kind"],
      ref: (i.url && byUrl.get(i.url)) || null,
      url: i.url,
      publisher: i.publisher,
    }))
    .sort((a, b) => a.date.localeCompare(b.date));
}

export function factText(e: GraphEdge, name: (id: number) => string): string {
  return `${name(e.source)} ${e.predicate.replace(/_/g, " ")} ${name(e.target)}${e.detail ? ` (${e.detail})` : ""}`;
}

const plural = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;

/** A lead paragraph built by code from counts only, so every word is true by construction. */
export function buildLead(d: EntityDetail, refs: number, typeLabel?: string | null): string {
  const st = groupStyle(d.kind);
  // the ontology type when known ("country", "media or publication platform"), else the stored kind
  const label = (typeLabel ?? st.singular).toLowerCase();
  const article = /^[aeiou]/i.test(label) ? "an" : "a";
  const where = d.country && !(typeLabel && /^country$/i.test(typeLabel)) ? ` in ${d.country}` : "";
  const what = `${d.name} is ${article} ${label}${where} tracked in the knowledge graph.`;
  if (!d.lines.length) return `${what} No verified fact about it yet.`;
  const others = d.neighbours.filter((n) => n.id !== d.id);
  const count = (k: GroupKey) => others.filter((n) => groupStyle(n.kind).key === k).length;
  const links = (
    [
      ["product", "market"],
      ["regulator", "regulator"],
      ["tso", "TSO"],
      ["regulation", "rule"],
      ["organisation", "company", "companies"],
    ] as [GroupKey, string, string?][]
  )
    .map(([k, one, many]) => [count(k), one, many] as const)
    .filter(([n]) => n > 0)
    .map(([n, one, many]) => plural(n, one, many));
  const linked = links.length ? ` It is linked to ${links.join(", ").replace(/, ([^,]*)$/, " and $1")}.` : "";
  return `${what} It has ${plural(d.lines.length, "verified fact")} from ${plural(refs, "source")}.${linked}`;
}

export function buildArticle(d: EntityDetail, company?: CompanyTimelineItem[] | null, typeLabel?: string | null): Article {
  const nameOf = (id: number) => d.neighbours.find((n) => n.id === id)?.name ?? `#${id}`;
  const { refs, refOf } = buildRefs(d.lines);
  return {
    lead: buildLead(d, refs.length, typeLabel),
    sections: buildSections(d.lines, refOf),
    timeline: company ? timelineFromCompany(company, refs) : timelineFromEdges(d.lines, refOf, nameOf),
    related: buildRelated(d),
    refs,
  };
}

/** Kinds that may have a company profile (GET /companies/{id}). */
export function mayBeCompany(kind: string): boolean {
  return kind === "organisation" || kind === "tso" || kind === "regulator";
}
