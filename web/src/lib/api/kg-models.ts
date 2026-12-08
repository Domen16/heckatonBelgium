/**
 * Shapes of the /kg/* endpoints (api/api/kg_routes.py): the knowledge graph read through the ontology.
 * Kept apart from models.ts so the graph work does not collide with other screens' types.
 */
import type { GraphAlert, GraphEdge } from "./models";

/** A value the data does not hold: shown as "unavailable", with the reason, never estimated. */
export interface Unavailable {
  available: false;
  reason: string;
}
export type Maybe<T> = T | Unavailable;
export const isUnavailable = (v: unknown): v is Unavailable =>
  typeof v === "object" && v !== null && (v as { available?: unknown }).available === false;

export type RelationStatus = "confirmed" | "verified" | "unverified" | "inferred" | "rejected";

export interface KgType {
  key: string;
  label: string;
  family: string;
  description: string;
  count: number;
}
export interface KgTypes {
  families: string[];
  types: KgType[];
  relation_types: { key: string; label: string; description: string; count: number }[];
  countries: { country: string; n: number }[];
  statuses: { key: RelationStatus; confidence: number }[];
}

export interface KgEntity {
  id: number;
  kind: string;
  name: string;
  type: string;
  type_label: string;
  family: string;
  canonical_key: string | null;
  country: string | null;
  type_confidence: number | null;
  lines: number;
  aliases: string[];
}

export interface KgEdge extends GraphEdge {
  relation_type: string;
  reads: { subject: number; object: number };
  status: RelationStatus;
  confidence: number;
}
export interface KgInferred {
  id: string;
  source: number;
  target: number;
  relation_type: "CO_MENTIONED";
  status: "inferred";
  confidence: number;
  documents: number[];
  note: string;
}
export interface KgNode {
  id: number;
  kind: string;
  name: string;
  type: string;
  type_label: string;
  family: string;
  canonical_key: string | null;
  country: string | null;
  lines: number;
  hop: number | null;
  alert?: GraphAlert | null;
}
export interface KgSubgraph {
  centre: number;
  hops: number;
  nodes: KgNode[];
  edges: KgEdge[];
  inferred: KgInferred[];
  document_evidence: { from: number; entity: number; documents: number[] }[];
  documents: { id: number; name: string }[];
  truncated: boolean;
  filters: {
    types: string[];
    relations: string[];
    countries: string[];
    since: string | null;
    until: string | null;
    status: string[];
    min_confidence: number;
  };
}

export interface KgPageLine extends KgEdge {
  other: { id: number | null; name: string | null; type: string | null };
}
export interface KgConnected {
  id: number;
  name: string;
  type: string;
  relation_types: string[];
  facts: number;
  latest: string | null;
  status: RelationStatus;
}
export interface KgEvidence {
  publisher: string;
  title: string | null;
  url: string | null;
  published_at: string | null;
  facts: number;
  quotes: string[];
  statuses: RelationStatus[];
}
export type Row = Record<string, string | number | boolean | null | string[]>;
export interface KgPage {
  id: number;
  merged_from: number | null;
  name: string;
  lead: string;
  flagged: { flag: string; actor: string; reason: string; at: string } | null;
  classification: {
    type: string;
    type_label: string;
    family: string;
    canonical_key: string | null;
    country: string | null;
    stored_kind: string;
    confidence: number | null;
    method: string | null;
    reason: string | null;
    by: string | null;
    at: string | null;
  };
  aliases: { alias: string; lang: string | null; origin: string }[];
  description: Maybe<{ text: string; note: string }>;
  counts: { facts: number; sources: number; connected: number; by_relation_type: Record<string, number>; by_status: Record<string, number> };
  metrics: Record<string, Maybe<Row[] | Row>>;
  recent_events: Maybe<KgPageLine[]>;
  timeline: KgPageLine[];
  connected: KgConnected[];
  projects: { linked: Maybe<KgConnected[]>; tenders?: Maybe<Row[]> };
  risks: Maybe<Row[]>;
  opportunities: Maybe<Row[]>;
  evidence: KgEvidence[];
  relevance_to_elia: {
    level: "self" | "direct" | "close" | "indirect" | "none";
    statement: string;
    direct_facts: number;
    path: { id: number; name: string; type: string }[];
    topics: { key: string; name: string; documents: number }[];
  };
  history: Maybe<{ version: number; at: string; summary: string; new_facts: number; type_key: string | null }[]>;
  generated_at: string;
}

export interface KgCheck {
  key: string;
  title: string;
  severity: "high" | "medium" | "low" | "info";
  count: number;
  items: Record<string, unknown>[];
  explain: string;
  previous: number | null;
  baseline: number | null;
}
export interface KgQualityRun {
  id: number;
  at: string;
  label: string | null;
  metrics: Record<string, number>;
  totals: Record<string, unknown>;
}
export interface KgQuality {
  latest: (KgQualityRun & { checks: KgCheck[]; rules_version: number }) | null;
  previous: KgQualityRun | null;
  baseline: KgQualityRun | null;
  history: KgQualityRun[];
  note?: string;
}
