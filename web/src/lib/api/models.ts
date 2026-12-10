/**
 * Response shapes of the market-radar API.
 *
 * Request bodies and paths are generated from /openapi.json (schema.d.ts, `npm run gen:api`).
 * The FastAPI endpoints declare no response models, so the generated responses are `unknown`;
 * these types mirror what api/api/main.py and agent/agent/evidence.py actually return.
 */

export type Role = "viewer" | "proposer" | "approver" | "admin";
export type Permission = "read" | "ask" | "propose" | "onboard" | "approve" | (string & {});
export type Severity = "info" | "notable" | "major";

export interface Me {
  username: string;
  display_name: string;
  role: Role;
  job_title: string | null;
  products: string[];
  regions: string[];
  is_demo: boolean;
  permissions: Permission[];
}

export interface DemoUser {
  username: string;
  display_name: string;
  role: Role;
  job_title: string | null;
}

export interface LoginResult {
  token: string;
  token_type: "bearer";
  expires_at: number;
  user: { username: string; display_name: string; role: Role };
}

/** One document or data fetch behind a feed item. */
export interface SourceRef {
  id: number;
  publisher: string;
  url: string | null;
  title: string | null;
  published_at: string | null;
  fetched_at: string | null;
}

export interface FeedItem {
  id: number;
  created_at: string;
  read_at: string | null;
  watch_id: number;
  watch_name: string;
  change_id: number;
  rule: string;
  severity: Severity;
  summary: string;
  happened_from: string;
  happened_to: string | null;
  old_value: number | null;
  new_value: number | null;
  unit: string | null;
  claim_ids: number[];
  source_ids: number[];
  publisher: string | null;
  title: string | null;
  supersedes: number | null;
  correction_reason: string | null;
  sources: SourceRef[];
}

export interface Watch {
  id: number;
  owner: string;
  name: string;
  active: boolean;
  template: string | null;
  topics: string[];
  publishers: string[];
  products: string[];
  regions: string[];
  rules: string[];
  overrides: Record<string, unknown>;
  min_severity: Severity;
  channel: "feed" | "email" | "teams";
  timing: "instant" | "daily" | "weekly";
  created_at: string;
  updated_at: string;
  notifications: number;
}

/** A citation attached to a sentence: one data value, a whole data fetch, or a document. */
export interface Citation {
  type: "claim" | "source" | "doc";
  id: number;
  publisher: string;
  url: string | null;
  label: string;
  title?: string | null;
  metric?: string;
  value?: string;
  happened_at?: string | null;
  published_at?: string | null;
  learned_at?: string | null;
}

export type Verdict = "supported" | "partly" | "not_supported";

export interface Sentence {
  text: string;
  /** Digests: headline / interpretation. Ask in Outlook mode: answer / fact / risk / prepare / gap. */
  section: "headline" | "interpretation" | "answer" | "fact" | "risk" | "prepare" | "gap" | "ask" | "reference" | null;
  citations: Citation[];
  code_check: { ok: boolean; reason?: string } | null;
  verification: { verdict: Verdict; reason: string; model: string } | null;
}

export interface RemovedSentence {
  text: string;
  reason: string;
  removed_by: "code" | "verifier" | (string & {});
}

export interface AskResult {
  question: string;
  /** "outlook": a look-ahead answer in sections (facts, risks, how to prepare, data gaps) */
  mode?: "outlook";
  /** Outlook mode's shape, picked from the question and the asker's persona: look-ahead, impact assessment of a
   *  change being considered (product manager), or a meeting brief about a company (key account manager) */
  brief?: "outlook" | "impact" | "meeting";
  /** section headings for this brief (answer, fact, risk, risk_col, prepare, ask, reference, gap) */
  headings?: Record<string, string>;
  /** meeting brief: the day the question is about (e.g. "Monday" resolved to a date) and the company */
  event_day?: string | null;
  company?: string | null;
  run_id: string;
  answer: string;
  answer_markdown: string;
  sentences: Sentence[];
  removed: RemovedSentence[];
  /** "yes, by <model>", "off" or "not verified (<error>)" */
  verified: string;
  verifier_cost_usd: number;
  verifier_latency_s: number;
  latency_s: number;
  sources: string[];
  tokens_in: number;
  tokens_out: number;
  cost_usd: number;
  spent_today_usd: number;
  daily_budget_usd: number;
  model: string;
  /** the standalone question the agent answered (a follow-up rewritten with the conversation's earlier turns) */
  asked_as?: string;
  /** charts the agent drew (make_chart), the checked text, and a table per chart */
  blocks?: import("./live-models").AskBlock[];
  /** set when the turn was saved */
  conversation_id?: number;
  turn_id?: number;
}

/** A saved Ask conversation in the sidebar. */
export interface AskConversationSummary {
  id: number;
  title: string;
  pinned: boolean;
  created_at: string;
  updated_at: string;
  turns: number;
}

export interface AskTurn {
  id: number;
  question: string;
  asked_as: string;
  created_at: string;
  result: AskResult;
}

export interface AskConversation extends Omit<AskConversationSummary, "turns"> {
  turns: AskTurn[];
}

export interface DigestSummary {
  id: number;
  watch_id: number | null;
  period_from: string;
  period_to: string;
  created_at: string;
  items: number;
  removed: number;
  cost_usd: number;
}

export interface Digest {
  id: number;
  watch_id: number | null;
  owner: string;
  period_from: string;
  period_to: string;
  created_at: string;
  markdown: string;
  change_ids: number[];
  model: string;
  tokens_in: number;
  tokens_out: number;
  cost_usd: number;
  sentences: Sentence[] | null;
  removed: RemovedSentence[] | null;
}

export interface Usage {
  days: { day: string; model: string; runs: number; tokens_in: number; tokens_out: number; cost_usd: number }[];
  today_usd: number;
  daily_budget_usd: number;
}

export interface WatchTemplate {
  key: string;
  name: string;
  description: string | null;
  topics: string[];
  publishers: string[];
  products: string[];
  regions: string[];
  rules: string[];
  overrides: Record<string, number>;
  min_severity: Severity;
}

export interface ChangeRule {
  name: string;
  enabled: boolean;
  params: Record<string, unknown>;
  description: string | null;
}

export type SourceStatus = "proposed" | "approved" | "rejected" | "disabled";

export interface SourceRow {
  id: number;
  name: string;
  publisher: string;
  type: "rss" | "api_json" | "page_listing" | "sitemap" | "custom";
  status: SourceStatus;
  start_url: string;
  allowed_domains: string[];
  schedule: "hourly" | "daily" | "weekly" | "manual";
  owner: string | null;
  updated_at: string;
  /** market | regulation | companies | news (migration 55); absent from an older API */
  collect_group?: "market" | "regulation" | "companies" | "news";
}

export interface OnboardingReport {
  url?: string;
  robots?: string;
  preview?: string[];
  warnings?: string[];
  checked_at?: string;
  checked_by?: string;
  feed_title?: string;
  terms_links?: { url: string; text: string }[];
  draft_config?: Record<string, unknown>;
  detected_type?: string;
  items_in_feed?: number;
  content_selector_choice?: string;
  [k: string]: unknown;
}

export interface SourceDetail extends SourceRow {
  config: Record<string, unknown>;
  legal_notes: string | null;
  terms_checked_on: string | null;
  max_items: number | null;
  min_interval_s: number | null;
  created_at: string;
  onboarding_report: OnboardingReport | null;
  history: { at: string; old_status: SourceStatus | null; new_status: SourceStatus; actor: string; reason: string | null }[];
  runs: {
    started_at: string;
    finished_at: string | null;
    status: string;
    items_new: number;
    items_unchanged: number;
    error: string | null;
  }[];
}

export interface OnboardResult {
  ok: boolean;
  dry_run: boolean;
  log: string[];
}

/** The alert an event bubble stands for, at its current version (a correction replaces the original). */
export interface GraphAlert {
  id: number;
  rule: string;
  severity: Severity;
  new_value: number | null;
  unit: string | null;
  happened_from: string | null;
  happened_to: string | null;
  corrected: boolean;
}

export interface GraphNode {
  id: number;
  kind: string;
  name: string;
  country: string | null;
  lines: number;
  /** only on event bubbles */
  alert?: GraphAlert | null;
}

export interface GraphEdge {
  id: number;
  source: number;
  target: number;
  predicate: string;
  detail: string | null;
  quote: string | null;
  origin: string;
  verdict: "supported" | "by_code" | (string & {});
  verdict_reason: string | null;
  verifier_model: string | null;
  happened_at: string | null;
  published_at: string | null;
  learned_at: string | null;
  chunk_id: number | null;
  change_id: number | null;
  citation: { publisher: string; url: string | null; title: string | null; label: string };
}

export interface Neighbourhood {
  center: number;
  depth: number;
  as_of: string | null;
  nodes: GraphNode[];
  edges: GraphEdge[];
}

export interface EntitySummary {
  id: number;
  kind: string;
  name: string;
  country: string | null;
  description: string | null;
  lines: number;
}

export interface EntityDetail {
  id: number;
  kind: string;
  name: string;
  country: string | null;
  description: string | null;
  created_by: string | null;
  merged_from_request: number | null;
  alert?: GraphAlert | null;
  aliases: string[];
  merges: { id: number; at: string; actor: string; merged: string; method: string; score: number | null; reason: string | null }[];
  neighbours: { id: number; kind: string; name: string }[];
  lines: GraphEdge[];
  rejected_lines: number;
}

export interface ResolverProposal {
  id: number;
  created_at: string;
  score: number;
  method: string;
  evidence: string;
  merge_this: { id: number; name: string; kind: string };
  into_this: { id: number; name: string; kind: string };
  llm_suggestion: "same" | "different" | "unsure" | null;
  llm_reason: string | null;
  llm_model: string | null;
}

export interface MergeLogRow {
  id: number;
  at: string;
  actor: string;
  action: "merge" | "undo";
  from_id: number;
  from_name: string;
  into_id: number;
  into_name: string;
  method: string;
  score: number | null;
  reason: string | null;
  undoes: number | null;
  proposal_id: number | null;
  in_force: boolean;
}

export interface RejectedLine {
  id: number;
  subject: string;
  predicate: string;
  object: string;
  detail: string | null;
  quote: string | null;
  verdict: string;
  verdict_reason: string | null;
  chunk_id: number | null;
  learned_at: string;
}

// ---------------------------------------------------------------- agent operations (GET /agents*, admins)
export type AgentKey =
  | "onboarding" | "collector" | "detector" | "graph" | "positions" | "companies" | "resolver" | "technology" | "geopolitics" | "financial" | "news" | "strategy" | "report"
  | "ask" | "digest" | "briefer" | "verifier" | "evals" | "delivery";
export type HealthState = "healthy" | "attention" | "degraded" | "failing" | "idle";
/** ok | warning | error drive health; neutral = simulated, stub, trap test, not checked */
export type Outcome = "ok" | "warning" | "error" | "neutral";

export interface AgentMetric {
  label: string;
  value: number | null;
  unit: "count" | "usd" | "pct";
}

export interface AgentSummary {
  key: AgentKey;
  actions: number;
  last_at: string | null;
  last_title: string | null;
  cost_usd: number;
  tokens: number;
  errors: number;
  warnings: number;
  health: { state: HealthState; label: string };
  metrics: AgentMetric[];
}

export interface AgentsOverview {
  days: number;
  since: string;
  now: string;
  agents: AgentSummary[];
  totals: {
    actions: number;
    cost_usd: number;
    today_usd: number;
    daily_budget_usd: number;
    supported_rate: number | null;
    sentences_judged: number;
    needs_attention: number;
  };
  /** rows[agent][bucket] = [actions, cost_usd] */
  heat: { start: string; bucket_seconds: number; buckets: number; rows: Record<AgentKey, [number, number][]> };
}

export type AgentRef =
  | { type: "run"; id: string }
  | { type: "source"; id: number }
  | { type: "change"; id: number }
  | { type: "eval"; id: number }
  | { type: "report"; id: number }
  | { type: "recommendation"; id: number };

export interface AgentEvent {
  key: string;
  agent: AgentKey;
  at: string;
  title: string;
  detail: string | null;
  outcome: Outcome;
  badge: string | null;
  run_id: string | null;
  ref: AgentRef | null;
  cost_usd: number;
  tokens: number;
}

export interface AgentActivity {
  items: AgentEvent[];
  total: number;
  next_before: string | null;
}

export type VerifierVerdict = "supported" | "partly" | "not_supported" | "not_verified";

export interface RunVerdict {
  n: number;
  at: string;
  sentence: string;
  cited: string[];
  verdict: VerifierVerdict;
  reason: string | null;
  model: string;
  latency_ms: number | null;
}

export interface AgentRun {
  run_id: string;
  agent: AgentKey;
  /** the raw label the agent logged, e.g. "verify meeting meeting 3" */
  label: string | null;
  /** readable, as in the activity log */
  title: string;
  outcome: Outcome | null;
  started_at: string;
  ended_at: string;
  models: string[];
  tokens_in: number;
  tokens_out: number;
  cost_usd: number;
  steps: {
    id: number;
    at: string;
    model: string;
    step: number;
    question: string | null;
    tokens_in: number;
    tokens_out: number;
    cost_usd: number;
  }[];
  verdicts: (RunVerdict & { kind: string; ref: string | null })[];
  checks: { run_id: string; at: string; model: string; verdicts: RunVerdict[] }[];
  parent: { run_id: string; question: string } | null;
  chat: { id: number; at: string; channel: string; username: string | null; status: string; question: string }[];
}

// ---------------------------------------------------------------- shell + overview (GET /shell, /overview)
export interface Ticker {
  key: "imbalance_price" | "marginal_incremental_price" | "marginal_decremental_price" | "system_imbalance";
  label: string;
  value: number;
  unit: string | null;
  at: string;
  previous: number | null;
}

export interface Shell {
  tickers: { as_of: string | null; items: Ticker[] };
  unread: number;
  review: { sources_waiting: number; resolver_pairs: number; total: number };
  health: { state: "healthy" | "degraded"; active_agents: number; agents: number; failing: number; attention: number };
}

export type OverviewRange = "24h" | "7d" | "30d" | "90d";

export interface PriceBand {
  id: number;
  from: string;
  to: string;
  severity: Severity;
  rule: string;
  value: number | null;
}

export interface AlertRow {
  id: number;
  rule: string;
  severity: Severity;
  happened_from: string;
  happened_to: string | null;
  new_value: number | null;
  unit: string | null;
  summary: string;
  title: string | null;
  publisher?: string | null;
  supersedes?: number | null;
}

export interface Overview {
  range: OverviewRange;
  day: string | null;
  start: string;
  end: string;
  as_of: string | null;
  /** new Elia data in the last hour */
  fresh: boolean;
  region: string;
  series: { t: string; v: number }[];
  threshold: number;
  bands: PriceBand[];
  kpis: {
    peak: { value: number; at: string; band: PriceBand | null } | null;
    price_events: { count: number; major: number; previous: number };
    sources: { count: number; publishers: string[] };
    alerts: { count: number } & Record<Severity, number>;
  };
  recent: AlertRow[];
  takeaways: { text: string; change_id: number | null }[];
  default_alert: number | null;
}

export interface ChangeStat {
  key: string;
  label: string;
  value: number;
  unit: string | null;
  hint: string | null;
}

export interface ChangePanel extends AlertRow {
  subject: string;
  detected_at: string;
  correction_reason: string | null;
  regions: string[];
  products: string[];
  sources: SourceRef[];
  entities: { id: number; kind: string; name: string; is_company: boolean }[];
  stats: ChangeStat[];
  trail: { step: string; at: string; by: string | null; detail: string | null }[];
  related: AlertRow[];
  /** the alert's bubble in the knowledge graph, if it has one */
  graph_entity: number | null;
  /** what else was true in the same quarter-hour / UTC day, from approved sources: context, never a cause */
  context?: {
    at: string | null;
    note?: string;
    values: { claim_id: number; source_id: number; predicate: string; label: string; value: number; unit: string | null; happened_at: string }[];
    outages: { id: number; asset_name: string; fuel: string | null; bidding_zone: string; unavailable_mw: number | null; planned: boolean; url: string | null }[];
    alerts: { id: number; rule: string; severity: Severity; happened_from: string; title: string | null; summary: string | null }[];
  };
}

// ------------------------------------------------------------------ companies (GET /companies/{cid}, /positions, /timeline)
export interface CompanyProfile {
  id: number;
  name: string;
  kind: string;
  country: string | null;
  description: string | null;
  org_type: string | null;
  typed_by: string | null;
  facts: number;
  other_names: string[];
  alerts: { id: number; rule: string; severity: Severity; summary: string; happened_from: string | null }[];
  watchers: number;
}

export interface CompanyPosition {
  id: number;
  topic_key: string | null;
  topic_name?: string | null;
  topic?: string | null;
  stance: string;
  statement: string;
  quote: string | null;
  publisher: string | null;
  title: string | null;
  url: string | null;
  published_at: string | null;
}

export interface PositionGroup {
  topic_key: string;
  topic: string;
  count: number;
  latest_stance: string;
  latest_at: string | null;
  stance_path: { stance: string; from: string; position_id: number }[];
  changed: boolean;
  positions: CompanyPosition[];
}

export interface CompanyTimelineItem {
  date: string | null;
  type: "fact" | "alert" | "outage" | (string & {});
  topic_key: string | null;
  stance: string | null;
  text: string;
  quote: string | null;
  publisher: string | null;
  title: string | null;
  url: string | null;
  ref: string;
}

// ------------------------------------------------------------------ search + wiki (GET /search, /documents, topics, markets, changes)
export type SearchType = "entity" | "document" | "topic" | "series" | "source" | "alert" | "tech";

export interface SearchHit {
  type: SearchType;
  id: string;
  /** entity kind, document kind, topic parent, series/source status, alert severity, tech kind */
  sub: string | null;
  title: string;
  meta: string | null;
  date: string | null;
  /** the matching words wrapped in [[ ]] */
  snippet: string | null;
  score: number;
  /** tech signals: the document they were read from */
  source_id?: number | null;
}

export interface SearchResult {
  query: string;
  words: string[];
  took_ms: number;
  total: number;
  counts: Partial<Record<SearchType, number>>;
  groups: { type: SearchType; total: number; hits: SearchHit[] }[];
}

export interface DocumentRow {
  id: number;
  title: string | null;
  publisher: string;
  url: string;
  kind: string | null;
  published_at: string | null;
  fetched_at: string;
  registry_id: number | null;
}

export interface TechSignal {
  id: number;
  tech_key: string;
  technology: string;
  kind: string;
  stage: string | null;
  project: string | null;
  title: string;
  value: number | null;
  unit: string | null;
  event_date: string | null;
  regions: string[];
  quote: string;
  publisher: string;
  url: string | null;
  source_id: number;
}

export interface DocumentDetail extends DocumentRow {
  registry_name: string | null;
  current_id: number;
  versions: { id: number; fetched_at: string }[];
  chunks: { id: number; chunk_index: number; text: string }[];
  topics: { topic_key: string; name: string; confidence: number; method: string; evidence: string | null }[];
  entity_id: number | null;
  facts: {
    id: number;
    source: number;
    source_name: string;
    source_kind: string;
    predicate: string;
    target: number;
    target_name: string;
    target_kind: string;
    detail: string | null;
    quote: string | null;
    verdict: string;
    happened_at: string | null;
  }[];
  alerts: { id: number; rule: string; severity: Severity; title: string; happened_from: string | null }[];
  tech_signals: TechSignal[];
  geo_signals?: GeoSignal[];
}

export interface TopicRow {
  key: string;
  name: string;
  description: string;
  parent: string | null;
  products: string[];
  keywords: string[];
  documents: number;
  events: number;
  next_event: string | null;
}

export interface TopicEvent {
  id: number;
  topic_key: string;
  topic: string;
  event_type: string;
  event_date: string;
  title: string;
  quote: string | null;
  source_id: number | null;
  publisher: string | null;
  document: string | null;
  url: string | null;
  published_at: string | null;
}

export interface TopicDocument {
  source_id: number;
  topic_key: string;
  confidence: number;
  method: string;
  evidence: string | null;
  publisher: string;
  title: string | null;
  url: string;
  published_at: string | null;
}

export interface MarketSeries {
  key: string;
  name: string;
  description: string | null;
  provider: string;
  dataset: string | null;
  unit: string | null;
  registry_id: number | null;
  status: string;
  status_note: string | null;
  products: string[] | null;
  topic_key: string | null;
  frequency: string | null;
  latest: Record<string, number | string | boolean | null> | null;
  flags_30d: number;
}

/** GET /consultations: one public consultation (CREG, ACER), status and deadline as the publisher states them. */
export interface ConsultationRow {
  id: number;
  publisher: string;
  code: string | null;
  title: string;
  status: "open" | "closed" | (string & {});
  opened_at: string | null;
  deadline: string | null;
  published_at: string | null;
  policy_area: string | null;
  language: string | null;
  url: string;
  source_id: number | null;
  days_left: number | null;
}

export interface MarketFlag {
  id: number;
  day: string;
  flag: string;
  severity: Severity;
  value: number | null;
  reason: string | null;
}

export interface MarketDay {
  day: string;
  points: number;
  complete: boolean;
  min: number | null;
  max: number | null;
  mean: number | null;
  p50: number | null;
  flags: MarketFlag[];
}

export interface MarketStats {
  key: string;
  name: string;
  unit: string | null;
  status: string;
  status_note: string | null;
  frequency: string | null;
  days: MarketDay[];
  months?: { month: string; value: number; change_pct: number | null; yoy_pct: number | null }[];
  flags?: MarketFlag[];
  note: string | null;
}

export interface ChangeDetail {
  id: number;
  asked_id: number;
  rule: string;
  severity: Severity;
  subject: string | null;
  predicate: string | null;
  happened_from: string | null;
  happened_to: string | null;
  detected_at: string;
  old_value: number | null;
  new_value: number | null;
  unit: string | null;
  summary: string | null;
  title: string | null;
  products: string[] | null;
  regions: string[] | null;
  publisher: string | null;
  supersedes: number | null;
  correction_reason: string | null;
  sources: { id: number; publisher: string; url: string | null; title: string | null; published_at: string | null; fetched_at: string }[];
  entities: { id: number; kind: string; name: string; is_company: boolean }[];
}

// ------------------------------------------------------------------ areas (GET /intel/cards, /outages, /technology, /companies)
export type IntelCategory = "market" | "regulatory" | "companies" | "infrastructure" | "technology" | "geopolitics" | "outages" | "summary";

export interface IntelCard {
  id: string;
  category: IntelCategory;
  kind: string;
  title: string;
  /** the one number or phrase to read first, e.g. "closes tomorrow", "158 MW unavailable" */
  headline: string | null;
  trend: string | null;
  text: string;
  sources: { publisher: string; url: string | null; published_at: string | null }[];
  happened_at: string | null;
  status: "verified" | "estimate" | "unconfirmed";
  severity: Severity;
  tags: { topics: string[]; companies: (number | string)[]; products: string[] };
  ask_prompt: string | null;
  ref: Record<string, unknown> | null;
}

export interface IntelCards {
  category: IntelCategory | null;
  count: number;
  cards: IntelCard[];
}

export interface IntelCategoryRow {
  key: IntelCategory;
  label: string;
  count: number;
  latest: string | null;
  next: string | null;
  note: string | null;
}

export interface Outage {
  id: number;
  feed: string;
  version: number;
  versions: number;
  state: "active" | "updated" | "cancelled" | (string & {});
  publisher: string;
  asset_name: string;
  asset_type: string;
  company_id: number | null;
  company_name: string | null;
  fuel: string | null;
  bidding_zone: string | null;
  border: string | null;
  installed_mw: number | null;
  unavailable_mw: number | null;
  available_mw: number | null;
  starts_at: string;
  ends_at: string | null;
  planned: boolean;
  reason: string | null;
  url: string | null;
  published_at: string | null;
}

export interface OutagesResponse {
  count: number;
  outages: Outage[];
  feeds: { key: string; name: string; provider: string; status: string; note: string | null }[];
  note: string;
}

export interface Technology {
  key: string;
  name: string;
  description: string;
  documents: number;
  signals: number;
  signals_be: number;
  latest: string | null;
}

export interface TechSignalsResponse {
  technology: string | null;
  count: number;
  signals: TechSignal[];
}

export type GeoKind = "event" | "measure" | "agreement" | "supply" | "risk";

/** A geopolitical theme (GET /geopolitics). `why` is a fixed note per theme, not a model's reading. */
export interface GeoTheme {
  key: string;
  name: string;
  description: string;
  documents: number;
  signals: number;
  signals_be: number;
  latest: string | null;
  why: string | null;
}

export interface GeoSignal {
  id: number;
  theme_key: string;
  theme: string;
  kind: GeoKind;
  title: string;
  value: number | null;
  unit: string | null;
  event_date: string | null;
  date_precision: "day" | "month" | "year" | null;
  regions: string[];
  quote: string;
  source_id: number;
  publisher: string;
  url: string | null;
  published_at: string | null;
  severity?: Severity;
}

export interface GeoSignalsResponse {
  theme: string | null;
  count: number;
  signals: GeoSignal[];
  why: string | null;
  country_names: Record<string, string>;
  note: string;
}

export interface CompanyRow {
  id: number;
  name: string;
  kind: string;
  country: string | null;
  org_type: string | null;
  facts: number;
}

export interface MeetingBriefRow {
  id: number;
  company_id?: number;
  company?: string;
  topic?: string | null;
  created_at?: string;
  [k: string]: unknown;
}

// ------------------------------------------------------------------ sources agent (GET /sources/health, /costs/daily)
export type HealthStatus = "ok" | "stale" | "failing" | "disabled" | "proposed" | (string & {});

export interface SourceHealthRow {
  registry_id: number;
  name: string;
  publisher: string;
  type: string;
  registry_status: SourceStatus;
  schedule: string;
  start_url: string;
  owner: string | null;
  checked_at: string | null;
  status: HealthStatus | null;
  reasons: string[] | null;
  last_run_at: string | null;
  last_run_status: string | null;
  last_ok_at: string | null;
  failures_in_row: number | null;
  runs_7d: number | null;
  new_items_7d: number | null;
  items_total: number | null;
  newest_item_at: string | null;
  terms_changed: boolean | null;
}

export interface SourcesHealth {
  checked_at: string | null;
  counts: Record<string, number>;
  sources: SourceHealthRow[];
}

export interface CostDay {
  day: string;
  cost_usd: number;
  by_job: { job: string; calls: number; runs: number; cost_usd: number }[];
  collector: { ok: number; errors: number; refused: number; new_items: number } | null;
}

export interface CostsDaily {
  daily_budget_usd: number;
  days: CostDay[];
  note: string;
}

// ------------------------------------------------------------------ topic map (GET /graph/map, /graph/path)
export interface MapTopic {
  key: string;
  name: string;
  count: number;
}

export interface MapNode {
  id: number;
  kind: string;
  name: string;
  country: string | null;
  lines: number;
  /** the cluster it sits in */
  topic: string;
  /** true when its documents had no subject and the cluster was taken from its linked entities */
  topic_inferred: boolean;
  /** subjects of its own documents, strongest first (counted in verified lines) */
  topics: { key: string; weight: number }[];
  latest: string | null;
  alert: GraphAlert | null;
}

export interface MapLink {
  source: number;
  target: number;
  /** fact: a verified line between the two; shared_documents: named together in several documents */
  kind: "fact" | "shared_documents";
  weight: number;
  predicates: string[];
  documents: number;
  latest: string | null;
}

export interface GraphMap {
  topics: MapTopic[];
  nodes: MapNode[];
  links: MapLink[];
  documents_folded: number;
  rules: { min_shared_documents: number; max_document_size: number };
}

export interface PathNode {
  id: number;
  kind: string;
  name: string;
  country: string | null;
}

export type PathLine = GraphEdge & { subject: string; object: string };

export interface GraphPath {
  from: PathNode;
  to: PathNode;
  found: boolean;
  nodes: PathNode[];
  hops: { from: number; to: number; lines: GraphEdge[] }[];
  /** every line on the chain (plus documents naming both ends), oldest first */
  timeline: PathLine[];
}

// ---------------------------------------------------------------- reporting (GET /reports, /recommendations)
export type RecStatus = "open" | "accepted" | "in_progress" | "done" | "dismissed";

/** A card frozen inside a report edition, with up to 3 sources. */
export interface ReportCard {
  id: string;
  category: string;
  title: string;
  text: string | null;
  headline: string | null;
  severity: Severity | null;
  status: string;
  happened_at: string | null;
  sources: { publisher?: string | null; url?: string | null; published_at?: string | null }[];
  /** not in the previous edition of the same period */
  new: boolean;
}

export interface ReportRec {
  id: number | null;
  department: string;
  action: string;
  from: string;
  kind: string;
  cards: string[];
  /** status when the edition was built */
  status: RecStatus;
  status_by: string | null;
  status_note: string | null;
  supported: boolean;
  new: boolean;
  /** the register's status now (added by the API) */
  current?: { id: number; status: RecStatus; status_by: string | null; status_at: string | null; supported: boolean } | null;
}

export interface ReportContent {
  title: string;
  period: "week" | "month";
  edition: number;
  period_start: string;
  period_end: string;
  at_a_glance: {
    verified_cards: number;
    new_since_last: number | null;
    areas_with_news: number;
    coming_up: number;
    risks: number;
    opportunities: number;
    open_recommendations: number;
    previous_edition: number | null;
  };
  top: ReportCard[];
  areas: { key: string; label: string; count: number; new?: number; cards: ReportCard[]; note: string | null }[];
  coming_up: ReportCard[];
  strategy: {
    run: { id: number; finished_at: string; cards_read: number; items: number; window_days: number } | null;
    items: { id: number; kind: "risk" | "opportunity"; title: string; summary: string; severity: string; confidence: string; horizon: string; why: string | null; cards: string[] }[];
    note: string | null;
  };
  recommendations: ReportRec[];
  no_longer_supported: ReportRec[];
  blind_spots: { kind: string; what: string; detail: string | null }[];
  labels: Record<string, string>;
  caveats: string[];
}

export interface Report {
  id: number;
  edition: number;
  period: "week" | "month";
  period_start: string;
  period_end: string;
  created_at: string;
  created_by: string;
  title: string;
  content: ReportContent;
  stats: { cards: number; new: number; cost_usd: number };
  strategy_run: number | null;
}

export interface ReportSummary {
  id: number;
  edition: number;
  period: "week" | "month";
  period_start: string;
  period_end: string;
  created_at: string;
  title: string;
  at_a_glance: ReportContent["at_a_glance"];
  cards: number;
  new: number;
}

export interface Recommendation {
  id: number;
  department: string;
  action: string;
  item_title: string;
  item_kind: string;
  card_ids: string[];
  created_at: string;
  status: RecStatus;
  status_by: string | null;
  status_at: string | null;
  status_note: string | null;
  supported: boolean;
  editions: number;
}

export interface RecommendationsResponse {
  count: number;
  by_status: Partial<Record<RecStatus, number>>;
  recommendations: Recommendation[];
  labels: Record<string, string>;
}

// ---------------------------------------------------------------- agent jobs (GET/POST /agents/jobs*, admins)
export interface AgentJobDef {
  key: string;
  agent: AgentKey;
  label: string;
  /** may call a language model (stops by itself at the daily budget) */
  paid: boolean;
  /** e.g. "agent strategy run": what the runner executes, for transparency */
  command: string;
}

export type AgentJobStatus = "queued" | "running" | "ok" | "capped" | "failed" | "cancelled";

export interface AgentJob {
  id: number;
  job: string;
  agent: AgentKey;
  label: string;
  paid: boolean;
  requested_by: string;
  requested_at: string;
  status: AgentJobStatus;
  started_at: string | null;
  finished_at: string | null;
  exit_code: number | null;
  /** the last lines the job printed */
  output: string | null;
}

export interface AgentJobs {
  items: AgentJob[];
  /** when the host runner last started or finished a job; null = it never ran */
  runner_last_seen: string | null;
}

// ------------------------------------------------------------------ newsletters (GET /newsletters, /newsletter-issues/{id})
export interface NewsletterSection {
  id?: number;
  position?: number;
  title: string | null;
  prompt: string;
}

export interface Newsletter {
  id: number;
  owner: string;
  title: string;
  intro: string | null;
  cadence: "daily" | "weekly" | "manual";
  send_hour: number;
  weekday: number;
  channel: "email" | "teams" | "log";
  email: string | null;
  active: boolean;
  sections: NewsletterSection[];
  last_issue_id?: number | null;
  last_issue_at?: string | null;
  last_sent_at?: string | null;
  issues?: number;
}

/** A matching alert in a section: picked by code from the period's alerts, its text as the agents wrote it. */
export interface NewsletterAlert {
  change_id: number;
  rule: string;
  severity: "major" | "notable" | "info";
  text: string;
  title: string | null;
  when: string;
  matched: number;
  links: { label: string; url: string; title: string | null }[];
}

export interface IssueSection {
  title: string;
  prompt: string;
  question: string;
  run_id: number | null;
  empty: boolean;
  sentences: Sentence[];
  alerts?: NewsletterAlert[];
  removed: RemovedSentence[];
  verified: boolean;
  cost_usd: number;
  tools: string[];
}

export interface NewsletterIssueSummary {
  id: number;
  title: string;
  period_from: string;
  period_to: string;
  created_at: string;
  trigger: "manual" | "schedule";
  sent_at: string | null;
  delivery: { status: string; target?: string; detail?: string } | null;
  cost_usd: number;
  sections: number;
  empty_sections: number;
}

export interface NewsletterIssue extends Omit<NewsletterIssueSummary, "sections" | "empty_sections"> {
  newsletter_id: number;
  owner: string;
  sections: IssueSection[];
  html: string;
  text_body: string;
  newsletter: { id: number; title: string; channel: string; email: string | null };
}
