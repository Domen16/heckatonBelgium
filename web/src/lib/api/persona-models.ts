/**
 * Response shapes of the persona endpoints (api/api/persona_routes.py, common/personas.json).
 * Kept apart from models.ts so the persona module stays one unit.
 */
import type { IntelCard, Severity } from "./models";

export type Availability = "published" | "not_connected" | "requires_authorized_integration";
export type BriefingFrequency = "shift" | "daily" | "weekly" | "off";
export type WidgetType =
  | "metrics" | "data_quality" | "anomalies" | "compare" | "intel" | "alerts" | "topic_docs" | "outages" | "gridmix"
  | "stakeholders" | "companies" | "meeting_briefs" | "strategy" | "consultations" | "technology" | "questions"
  | "briefing" | "unavailable" | "meetings" | "capacity" | "assessments";

export interface Option { key: string; label: string }
export interface MarketOption extends Option { products: string[]; topics: string[] }

export interface PersonaWidget { type: WidgetType; title?: string; params?: Record<string, unknown>; hidden?: boolean }
export interface BriefingTemplate { key: string; title: string; hours: number; sections: string[] }

export interface Persona {
  key: string;
  name: string;
  short: string;
  kind: "operational" | "functional";
  priority: number;
  department: string;
  summary: string;
  source_note?: string;
  responsibilities: string[];
  markets: string[];
  countries: string[];
  products: string[];
  topics: string[];
  technologies: string[];
  data_sources: string[];
  intel_categories: Record<string, number>;
  default_metrics: string[];
  unavailable_metrics: string[];
  widgets: PersonaWidget[];
  suggested_questions: string[];
  alerts: { template?: string; min_severity: Severity; channel: string; timing: string; rules: string[] };
  briefings: BriefingTemplate[];
  recency_half_life_hours: number;
}

export interface MetricDef {
  id: string;
  label: string;
  unit?: string;
  series?: string;
  availability: Availability;
  source: string;
  note?: string;
  products?: string[];
  availability_text?: string;
}

export interface PersonaRegistry {
  version: number;
  note: string;
  availability: Record<Availability, string>;
  personas: Persona[];
  metrics: MetricDef[];
  widgets: { type: WidgetType; title: string; description: string }[];
}

export interface ProfileOptions {
  personas: Pick<Persona, "key" | "name" | "short" | "kind" | "priority" | "department" | "summary" | "source_note" | "markets" | "countries" | "products" | "topics" | "technologies">[];
  markets: MarketOption[];
  countries: Option[];
  products: Option[];
  frequencies: { key: BriefingFrequency; label: string }[];
  topics: { key: string; name: string; parent: string | null }[];
  technologies: { key: string; name: string; parent: string | null }[];
  companies: { id: number; name: string; kind: string; country: string | null }[];
}

export interface Profile {
  persona: string;
  markets: string[];
  countries: string[];
  products: string[];
  companies: number[];
  technologies: string[];
  topics: string[];
  briefing_frequency: BriefingFrequency;
  widgets: PersonaWidget[] | null;
  onboarded_at: string;
  updated_at: string;
  is_demo: boolean;
}

export interface MyProfile {
  username: string;
  needs_onboarding: boolean;
  profile: Profile | null;
  persona: Persona | null;
  note: string;
}

export interface ProfileIn {
  persona: string;
  markets: string[];
  countries: string[];
  products: string[];
  companies: number[];
  technologies: string[];
  topics: string[];
  briefing_frequency: BriefingFrequency;
  create_alerts?: boolean;
}

export interface WorkspaceWidget {
  id: string;
  type: WidgetType;
  title: string;
  description: string;
  params: Record<string, unknown>;
  hidden: boolean;
}

export interface Workspace {
  needs_onboarding: boolean;
  persona: Persona | null;
  profile: Profile | null;
  customised?: boolean;
  widgets: WorkspaceWidget[];
  suggested_questions?: string[];
  briefings?: BriefingTemplate[];
  unavailable?: MetricDef[];
  note?: string;
}

export type FreshnessState = "fresh" | "late" | "stale" | "no_data";

export interface MetricValue extends MetricDef {
  status?: string;
  frequency?: string;
  provider?: string;
  value: number | null;
  at?: string;
  claim_id?: number;
  source_id?: number;
  day: { day: string; points: number; complete: boolean; min: number; max: number; mean: number; p50: number; min_at: string; max_at: string } | null;
  freshness: { state: FreshnessState; age_hours: number | null; text: string; expected?: string } | null;
  quality?: { complete_day: boolean; points: number };
}

export interface SimilarFlag { id: number; day: string; severity: Severity; value: number | null; reason: string; days_before: number; value_gap_pct: number | null }
export interface Anomaly {
  id: number;
  series: string;
  name: string;
  unit: string;
  day: string;
  flag: string;
  severity: Severity;
  value: number | null;
  reason: string;
  context: { title?: string; kind?: string }[];
  similar: SimilarFlag[];
}

export type RelevanceLevel = "high" | "medium" | "low";
export interface Relevance {
  score: number;
  level: RelevanceLevel;
  why: string;
  reasons: { factor: string; effect: "+" | "-"; text: string }[];
  factors: Record<string, number>;
}
export type RankedCard = IntelCard & { relevance: Relevance };
export interface MyIntel { needs_onboarding: boolean; persona?: string; count: number; cards: RankedCard[]; method?: string }

export interface BriefingSection { key: string; title: string; items: unknown[]; empty: string | null }
export interface Briefing {
  template: BriefingTemplate;
  persona: string;
  generated_at: string;
  since: string;
  sections: BriefingSection[];
  markdown: string;
  note: string;
}
