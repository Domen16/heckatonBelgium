export type SeriesMeta = {
  id: string
  name: string
  unit: string
  category: string
  source: string
  source_url: string | null
  license: string | null
  resolution: string | null
  description: string | null
  n: number | null
  first_ts: string | null
  last_ts: string | null
  last_fetched: string | null
}

export type SeriesData = {
  t: number[]
  v: number[]
  lo: number[] | null
  hi: number[] | null
  aggregated: boolean
}

export type ObservationsResp = {
  start: string
  end: string
  bucket_seconds: number
  series: Record<string, SeriesData>
}

export type Latest = {
  id: string
  name: string
  unit: string
  ts: string
  value: number
  quality: string | null
  fetched_at: string
}

export type EventItem = {
  id: number
  rule: string
  series_id: string
  severity: 'warning' | 'serious' | 'critical'
  title: string
  detail: string | null
  ts_start: string
  ts_end: string
  peak_ts: string
  peak_value: number
  threshold: number
  n_points: number
  peak_quality: string | null
  series_name: string | null
  series_unit: string | null
  series_source?: string
  series_source_url?: string
  series_license?: string
}

export type RuleInfo = { id: string; series_id: string; label: string; threshold: number; unit: string; compare_to: string | null }

export type EventsResp = {
  total: number
  events: EventItem[]
  counts: { rule: string; severity: string; n: number }[]
  rules: RuleInfo[]
}

export type NewsLabels = {
  labeler?: 'human' | 'claude' | 'local' | null
  importance?: 'high' | 'medium' | 'low' | 'none' | null
  products?: string[] | null
  item_type?: string | null
  markets?: string[] | null
  companies?: string[] | null
  votes?: number | null
}

export type NewsItem = NewsLabels & {
  id: number
  source: string
  url: string | null
  title: string
  summary: string | null
  language: string | null
  scope: string | null
  published_at: string | null
  fetched_at?: string
}

export type Fact = {
  id: string
  analyst: string
  text: string
  series: string[]
  source: string
  url: string | null
  ts_from: string | null
  ts_to: string | null
  quality: string | null
}

export type MatchedNews = NewsItem & { ref: string; score: number; why: string[]; also: { source: string; url: string | null }[] }

export type Sentence = { text: string; cites: string[]; kind: 'fact' | 'interpretation' }

export type Briefing = {
  id?: number
  event_id: number
  created_at: string
  trigger: string
  provider: string | null
  model: string | null
  facts: Fact[]
  news: { window: { start: string; end: string }; n_candidates: number; labelled: number; items: MatchedNews[]; analysts: string[]; products: string[] }
  narrative: { headline: string | null; summary: Sentence[]; drivers: Sentence[]; unknowns: string[] } | null
  checks: { sentences: number; kept: number; dropped: { section: string; text: string; problems: string[] }[]; citations: number; ok: boolean; attempts?: number } | null
  error: string | null
  ms: number
}

export type LlmInfo = { provider: string | null; model: string | null; max_calls_per_min: number }

export type ChatSource = { n: number; kind: 'data' | 'news' | 'event'; title: string; url: string | null; date: string | null; publisher: string | null }

export type ChatStep = { tool: string; args: Record<string, unknown>; ms: number; ok: boolean; summary: string }
export type ChatChecks = {
  citations: number; unknown_markers_removed: number[]; sentences_with_numbers_without_source: string[]; ok: boolean
  charts?: number; charts_not_placed?: number[]
}

type ChartBase = { n: number; title: string; cite: string; window: [string, string]; unit: string }
export type LineChartSpec = ChartBase & {
  kind: 'line'; bucket_minutes: number; reference_lines: number[]
  series: { id: string; label: string; t: number[]; v: number[]; lo: number[] | null; hi: number[] | null; aggregated: boolean }[]
}
export type BarChartSpec = ChartBase & {
  kind: 'bar'; categories: string[]; agg: string; group_by: string; series: { id: string; label: string; v: (number | null)[] }[]
  /** dashed horizontal lines, e.g. the 95% band of a partial autocorrelation */
  reference_lines?: number[]
}
export type ScatterChartSpec = ChartBase & {
  kind: 'scatter'; count: number
  x: { id: string; label: string; unit: string }; y: { id: string; label: string; unit: string }
  points: [number, number, number][]; fit: { slope: number; intercept: number; r: number }
}
export type HistogramChartSpec = ChartBase & {
  kind: 'histogram'; label: string; edges: number[]; counts: number[]; count: number; clipped: boolean
  percentiles: Record<string, number>; reference_lines: number[]
}
export type ProfileChartSpec = ChartBase & {
  kind: 'profile'; band: string; series: { id: string; label: string; v: (number | null)[]; lo: (number | null)[]; hi: (number | null)[] }[]
}
export type ChartSpec = LineChartSpec | BarChartSpec | ScatterChartSpec | HistogramChartSpec | ProfileChartSpec

export type ChatResp = {
  id: number
  created_at?: string
  answer: string | null
  sources: ChatSource[]
  steps: ChatStep[]
  checks: ChatChecks | null
  charts: ChartSpec[]
  provider: string | null
  model: string | null
  error: string | null
  ms: number
  conversation_id?: string | null
  title?: string | null
}

export type Conversation = { id: string; title: string; pinned: boolean; created_at: string; updated_at: string; turns: number }
export type ConversationTurn = Omit<ChatResp, 'conversation_id' | 'title'> & { question: string; created_at: string; votes: number | null }
export type ConversationFull = Omit<Conversation, 'turns'> & { turns: ConversationTurn[] }

export type StreamEvent =
  | { type: 'start'; conversation_id: string | null; title: string | null }
  | ({ type: 'step' } & ChatStep)
  | { type: 'done'; result: ChatResp }
  | { type: 'error'; error: string }

/** POST a question and read server-sent events until the answer is done. */
export async function chatStream(body: {
  question: string; profileId: string | null; conversationId: string | null; role?: string | null
}, onEvent: (e: StreamEvent) => void, signal?: AbortSignal): Promise<void> {
  const r = await fetch('/api/chat/stream', {
    method: 'POST', signal, headers: { 'Content-Type': 'application/json', Accept: 'text/event-stream' },
    body: JSON.stringify({
      messages: [{ role: 'user', content: body.question }], profile_id: body.profileId,
      conversation_id: body.conversationId, role: body.role || null,
    }),
  })
  if (!r.ok || !r.body) {
    let msg = `${r.status} ${r.statusText}`
    try { const b = await r.json(); if (b?.detail) msg = typeof b.detail === 'string' ? b.detail : JSON.stringify(b.detail) } catch { /* not JSON */ }
    throw new Error(msg)
  }
  const reader = r.body.pipeThrough(new TextDecoderStream()).getReader()
  let buf = ''
  for (;;) {
    const { value, done } = await reader.read()
    if (done) break
    buf += value
    let i: number
    while ((i = buf.indexOf('\n\n')) >= 0) {
      const chunk = buf.slice(0, i)
      buf = buf.slice(i + 2)
      const data = chunk.split('\n').filter((l) => l.startsWith('data:')).map((l) => l.slice(5).trimStart()).join('\n')
      if (data) onEvent(JSON.parse(data) as StreamEvent)
    }
  }
}

export type AiStatus = {
  llm: LlmInfo
  classifier: { enabled: boolean; url: string | null; model: string | null; reachable: boolean | null }
  labels: Record<string, number>
  briefings: { total: number; with_text: number }
  chats: number
  roles: Record<string, string>
  taxonomy: { importance: string[]; products: string[]; item_types: string[]; markets: string[]; stances: string[] }
}

export type Agreement = { n: number; relevant_accuracy?: number; relevant_precision?: number | null; relevant_recall?: number | null; importance_exact?: number; item_type_exact?: number; products_f1?: number | null }

export type AiStats = {
  labelled_items: number
  by_labeler: Record<string, number>
  agreement: Record<string, Agreement>
  splits: Record<string, number>
  feedback: Record<string, { up: number; down: number }>
  unlabelled: number
}

export type LabelRow = { labeler: string; model: string | null; importance: string; products: string[]; item_type: string | null; markets: string[]; companies: string[]; stance: string | null; reason: string | null }

export type ReviewItem = NewsItem & { labels: Record<string, LabelRow> }

export type LabelIn = { importance: string; products: string[]; item_type: string; markets: string[]; companies: string[]; stance: string }

export type EventDetailResp = {
  event: EventItem
  compare_to: string | null
  news_window: { start: string; end: string }
  news: NewsItem[]
}

export type JobStatus = {
  job: string
  started_at: string
  finished_at: string | null
  status: 'running' | 'ok' | 'error'
  n_rows: number | null
  message: string | null
  last_ok: string | null
  errors_24h: number
  runs_24h: number
}

export type SyncState = { key: string; oldest: string | null; target: string | null; done: boolean; info: string | null; updated_at: string }

export type StatusResp = {
  now: string
  jobs: JobStatus[]
  sync_state: SyncState[]
  db: { db_bytes: number; observations_estimate: number; news: number; events: number; series: number }
  recent_errors: { job: string; started_at: string; message: string | null }[]
  config: { backfill_start: string; price_zones: string[]; fcr_backfill_days: number; entsoe_enabled: boolean; user_agent: string }
}

type Params = Record<string, string | number | undefined | null>

function qs(params: Params): string {
  const p = new URLSearchParams()
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== null && v !== '') p.set(k, String(v))
  const s = p.toString()
  return s ? `?${s}` : ''
}


// ---------------------------------------------------------------- personalisation
export type ItemKind = 'series' | 'rule' | 'product' | 'item_type' | 'market' | 'company'
export type ItemState = 'track' | 'maybe' | 'off'
export type Origin = 'llm' | 'similarity' | 'dependency' | 'user'
export type Option = { kind: ItemKind; key: string; label: string; group: string; unit?: string }
export type ProfileItem = Option & { state: ItemState; origin: Origin | null; reason: string | null; score: number | null }
export type Backtest = {
  days: number; points: number; episodes: number; per_week: number; last: string | null; note: string | null
  data_from?: string | null; data_to?: string; examples: { start: string; end: string; peak: number; peak_at: string }[]
  range?: { min: number; p50: number; max: number }
}
export type Op = 'above' | 'below' | 'outside'
export type Watch = {
  id?: number; series_id: string; minus_series: string | null; op: Op; level: number; enabled: boolean
  origin: 'llm' | 'user' | null; reason: string | null; label?: string; unit?: string; sensitivity?: string
  backtest?: Backtest; alerts?: number; liked?: number; disliked?: number; hint?: string
}
export type Suggestion = {
  label: string; summary: string; keywords: string[]; min_importance: 'high' | 'medium' | 'low'
  items: ProfileItem[]; watches: Watch[]
  method: { llm: string | null; llm_error: string | null; embeddings: string | null; links: boolean | null }
}
export type Profile = {
  id: string; label: string; description: string; summary: string | null; keywords: string[]
  min_importance: 'high' | 'medium' | 'low'; news_alerts: boolean; items: ProfileItem[]; watches: Watch[]
  change_alerts: boolean; change_sensitivity: Sensitivity; muted_detectors: DetectorId[]
  unread: number; created_at: string; updated_at: string
}
export type ProfileIn = Omit<Profile, 'id' | 'unread' | 'created_at' | 'updated_at'> & { suggestion?: unknown }
export type DetectorId = 'shift' | 'volatility' | 'trend' | 'shape' | 'record' | 'decouple'
  | 'cycle' | 'step' | 'distribution' | 'band' | 'extremes' | 'persistence' | 'fundamentals' | 'convergence' | 'joint'
/** A chart stored with a finding: daily or hourly values over time, or a pattern over the 24 hours. */
export type FindingChart =
  | { type: 'time'; unit: string; lines: { label: string; t: number[]; v: number[]; dash?: boolean }[]
      ref: { value: number; label: string }[]; highlight: [number, number] }
  | { type: 'profile'; unit: string; lines: { label: string; v: (number | null)[]; lo?: (number | null)[]; hi?: (number | null)[] }[] }
  | { type: 'bars'; unit: string; categories: string[]; series: { label: string; v: (number | null)[] }[] }
export type Finding = {
  id: number; detector: DetectorId; signal: string; signal_kind: 'series' | 'error' | 'spread' | 'pair' | 'model' | 'coupling' | 'pack'
  series_id: string; other_series: string | null; category: string | null; direction: number
  day_from: string; day_to: string; peak_day: string; value: number | null; baseline: number | null
  every_days: number; beyond: boolean; history_days: number; title: string; detail: string; chart: FindingChart | null
  created_at: string; updated_at: string
}
export type FindingRef = { id: number; detector: DetectorId; title: string; every_days: number; beyond: boolean; signal?: string }
/** A power plant outage reported on the ENTSO-E Transparency Platform (REMIT). kind 'forced' = unplanned. */
export type Outage = {
  id: string; unit: string | null; plant: string | null; zone: string; zone_label: string; fuel: string
  kind: 'planned' | 'forced'; unavailable_mw: number; nominal_mw: number | null; start: string; end: string
  reason: string | null; published_at: string | null; revision: number; series: string
}
export type OutageZone = {
  zone: string; label: string; total_mw: number; forced_mw: number; long_mw: number; units: number; by_fuel: Record<string, number>
}
export type OutageState = 'now' | 'upcoming' | 'recent' | 'all'
export type OutagesResp = {
  enabled: boolean; zones: string[]; summary: { at?: string; zones: OutageZone[] }
  counts: Record<string, Record<'now' | 'upcoming' | 'recent', number>>; fuels: string[]; items: Outage[]
  last_run: { started_at: string; finished_at: string | null; status: string; n_rows: number | null; message: string | null } | null
  backfill: { key: string; oldest: string | null; target: string | null; done: boolean; info: string | null }[]
  long_days: number
  /** per zone: reports covering today have all loaded (the history loads in the background) */
  complete: Record<string, boolean>
}
export type AlertContext = {
  signal: string; series: string[]; findings: number[]; same_time: FindingRef[]
  news: { id: number; title: string; url: string | null; source: string; published_at: string | null; why: string[] }[]
  outages?: Outage[]
}
export type Alert = {
  id: number; kind: 'watch' | 'news' | 'event' | 'change'; title: string; detail: string | null; why: string | null
  ts_start: string | null; ts_end: string | null; peak_ts: string | null; peak_value: number | null; score: number | null
  created_at: string; updated_at: string; read_at: string | null; rating: number | null
  watch_id: number | null; news_id: number | null; event_id: number | null; finding_id: number | null
  series_id: string | null; minus_series: string | null; url: string | null; news_source: string | null
  detector?: DetectorId | null; direction?: number | null; signal_kind?: Finding['signal_kind'] | null; every_days?: number | null; beyond?: boolean | null
  history_days?: number | null; day_from?: string | null; day_to?: string | null; peak_day?: string | null
  chart?: FindingChart | null; context?: AlertContext | null; group?: FindingRef[]
  decision?: LayaBrief | null
  investigation?: { id: number; status: InvestigationStatus; headline: string | null } | null
}
/** One specialist agent in Laya's plan, with the evidence products it gets and Laya's question. */
export type PlanItem = { id: string; evidence: string[]; question: string }
export type LayaBrief = {
  id: number; source: 'laya' | 'rules'; mode: 'rules' | 'shadow' | 'live' | 'offline'; model: string | null
  important: boolean; rules_important: boolean; score: number | null; reason: string | null; agents: PlanItem[]
  latency_ms?: number | null; error?: string | null; created_at?: string
}
export type InvestigationStatus = 'queued' | 'running' | 'done' | 'failed'
export type EvidenceItem = {
  key: string; product: string; series: string; title: string; text: string; numbers: Record<string, number | null>
  charts: ChartSpec[]; cite: string; requested_by: string; error?: boolean
}
export type AgentRun = {
  id: string; name: string; question: string | null; evidence: string[]; text: string; steps: ChatStep[]
  model: string | null; ms: number; error: string | null
}
export type Conclusion = {
  headline: string; what_happened: string; not_explained: string; disagreements: string; watch_next: string[]
  confidence: 'low' | 'medium' | 'high'
  /** News checks only: whether the news shows in the data yet. */
  impact?: NewsImpact; impact_detail?: string
  causes: { cause: string; confidence: 'low' | 'medium' | 'high'; support: string; agents: string[] }[]
}
export type Investigation = {
  id: number; alert_id: number | null; status: InvestigationStatus; trigger: 'auto' | 'manual'; plan: PlanItem[]
  evidence: EvidenceItem[] | null; agents: AgentRun[] | null; conclusion: Conclusion | null; sources: ChatSource[] | null
  checks: { ok: boolean; unverified_numbers: Record<string, string[]> } | null
  provider: string | null; model: string | null; error: string | null; created_at: string; started_at: string | null; finished_at: string | null
}
export type InvestigationResp = { investigation: Investigation | null; decision: LayaBrief | null; llm: LlmInfo; agents: Record<string, string> }
export type Agent = { id: string; name: string; specialty: string; focus: string[]; builtin: boolean; enabled: boolean; created_at: string; updated_at: string }
export type AgentIn = { name: string; specialty: string; focus: string[]; enabled: boolean }
export type LayaVs = { n: number; accuracy: number | null; precision: number | null; recall: number | null
  said_important: number | null; gold_important: number | null; agents_f1: number | null }
/** One who decided: a Laya model (by name) or "rules". vs: against each labeller's labels. */
export type LayaWho = { who: string; n: number; important: number; agree_rules: number | null; last: string | null; vs: Record<string, LayaVs> }
/** One typed question Laya answers (convaiinnovations/laya). */
export type LayaQuestion = { type: 'choice' | 'score'; instructions: string; criteria: Record<string, string> | string[] }
/** training/results/laya-*.json: the fitted Laya on the held-out cards. */
export type LayaFit = { items: number; important_accuracy: number | null; important_precision: number | null; important_recall: number | null
  said_important: number | null; gold_important: number | null; agents_f1: number | null
  score_mae: number | null; median_seconds: number | null; model: string; device: string; news?: NewsFit
  fit?: { n_rows: number; n_fit: number; n_calibrate: number; serving: string[]; kept: string[]; seconds: number
    heads: Record<string, { fitted: boolean; used_by_auto: boolean; cv_accuracy: number | null; engine_accuracy: number | null; examples: number }> } }
export type Prf = { precision: number | null; recall: number | null; f1: number | null; positives: number }
/** fit_laya.py on the held-out news items (app/ai/news_laya.py's questions). */
export type NewsFit = { items: number; power_accuracy: number; power: Prf; topic_accuracy: number | null; timing_accuracy: number | null
  region_accuracy: number | null; importance_accuracy: number | null; importance_mae: number | null
  categories: Prf; inspect: Prf; inspect_strict_rule: Prf; roles: Prf; median_seconds: number | null }
export type LayaServer = { id: string; engine: string; questions: Record<string, LayaQuestion>; fitted_at: string | null; fit: LayaFit | null
  zero_shot_news?: NewsFit | null }
export type LayaResp = {
  status: { mode: 'rules' | 'shadow' | 'live'; api: 'laya' | 'openai'; url: string | null; model: string | null; reachable: boolean | null
    prompt_version: string; server?: LayaServer | null }
  stats: { decisions: number; models: LayaWho[]; labels: Record<string, number> }
  heldout_rules: LayaVs; agent_p: number
  news: { mode: 'off' | 'shadow' | 'live'; enabled: boolean; decided: number; power: number; inspect: number; alerts: number
    roles: Record<string, string | null> }
  system_prompt: string; investigations: { status: InvestigationStatus; trigger: string; n: number }[]
  per_day: number; auto: boolean; relax: number
}
/** One story through the pipeline (Admin -> Pipeline): the decision, the change that triggered it, the latest investigation. */
export type PipelineRow = Omit<LayaBrief, 'mode'> & {
  mode: LayaBrief['mode'] | 'rerun'; profile_id: string | null; profile_label: string | null; finding_id: number; n_findings: number
  title: string | null; detector: DetectorId | null; direction: number | null; every_days: number | null; beyond: boolean | null
  history_days: number | null; category: string | null; day_from: string | null; day_to: string | null
  alert_id: number | null; p_important: number | null
  inv_id: number | null; inv_status: InvestigationStatus | null; inv_plan: PlanItem[] | null; headline: string | null; inv_finished: string | null
}
export type PipelineShow = 'all' | 'laya' | 'important' | 'investigated'
export type NewsImpact = 'already visible' | 'expected' | 'none visible' | 'unclear'
/** Laya's classification of one news item (app/ai/news_laya.py), with what it decided. */
export type NewsDecision = {
  id: number; news_id: number; model: string | null; mode: 'shadow' | 'live' | 'rerun'; power: boolean; p_power: number | null
  topic: string | null; timing: 'now' | 'future' | 'background' | null; importance: 'none' | 'low' | 'medium' | 'high' | null
  region: 'BE' | 'neighbours' | 'EU' | 'elsewhere' | null; categories: Record<string, number>; inspect: boolean; p_inspect: number | null
  roles: { profile_id: string; label: string | null; p: number; notify: boolean }[]; agents: PlanItem[]
  error: string | null; latency_ms: number | null; created_at: string
}
export type NewsPipelineRow = NewsDecision & {
  title: string; source: string; scope: string | null; language: string | null; url: string | null; published_at: string | null
  inv_id: number | null; inv_status: InvestigationStatus | null; headline: string | null; impact: NewsImpact | null; alerts: number
}
export type NewsPipelineShow = 'all' | 'power' | 'inspect' | 'investigated'
export type NewsPipelineList = { items: NewsPipelineRow[]; counts: Record<NewsPipelineShow, number>; waiting: number; mode: string; enabled: boolean }
export type NewsLayaLabels = { power: boolean; topic?: string; timing?: string; importance?: number; region?: string
  categories?: string[]; inspect?: boolean; roles?: string[] }
export type NewsAnswer = { choice?: string; probabilities?: Record<string, number>; score?: number }
export type NewsPipelineTrace = {
  decision: NewsDecision & { card: string; answers: Record<string, NewsAnswer> | null }
  item: NewsItem | null
  labels: { labeler: string; labels: NewsLayaLabels; reason: string | null; model: string | null; created_at: string }[]
  alerts: { id: number; profile_id: string; label: string | null; created_at: string }[]
  investigations: (Investigation & { news_id: number | null; news_decision_id: number | null; target: Record<string, unknown> })[]
  others: { id: number; mode: string; power: boolean; inspect: boolean; importance: string | null; created_at: string }[]
  categories: Record<string, string>; timing: Record<string, string>; regions: Record<string, string>; topics: Record<string, string>
  checks: { label: string; ok: boolean }[]; notify_rule: string; cut: number; mode: string
}
export type PipelineList = { items: PipelineRow[]; counts: Record<PipelineShow, number>; laya: { api: string; model: string; mode: string } }
export type PipelineTrace = {
  decision: Omit<LayaBrief, 'mode'> & { mode: LayaBrief['mode'] | 'rerun'; profile_id: string | null; finding_id: number; findings: number[]
    card: string; raw: string | null; prompt_version: string; p_important: number | null }
  profile: { id: string; label: string | null; description: string | null } | null
  story: (Finding & { series_name: string | null })[]
  alert: { id: number; title: string; why: string | null; created_at: string } | null
  labels: { labeler: 'claude' | 'human' | 'thumb'; important: boolean; score: number | null; agents: PlanItem[] | null; reason: string | null; model: string | null; created_at: string }[]
  investigations: (Investigation & { decision_id: number | null; target: Record<string, unknown> })[]
  others: { id: number; source: string; model: string | null; mode: string; important: boolean; created_at: string }[]
  agent_p: number; llm: LlmInfo
}
/** What serve_laya.py answers for one card (stored as the decision's raw answer). */
export type LayaRaw = { model: string; important: boolean; p_important: number; level: number; level_name: string; score: number
  agents: { id: string; p: number }[]; seconds: number }
export type LayaLabel = { important: boolean; agents: PlanItem[] | null; reason: string | null }
export type LayaDecisionRow = LayaBrief & {
  profile_id: string | null; profile_label: string | null; finding_id: number; title: string | null; detector: DetectorId | null
  every_days: number | null; beyond: boolean | null; labels: Partial<Record<'claude' | 'human' | 'thumb', LayaLabel>>
}
export type LayaDecisionFull = LayaBrief & { card: string; raw: string | null; prompt_version: string; labels: (LayaLabel & { labeler: string; model: string | null })[] }
export type Sensitivity = 'rare' | 'normal' | 'more'
export type FindingsResp = {
  items: Finding[]; counts: Record<string, { detector: string; n: number; n30: number; n90: number }>
  last_run: { started_at: string; finished_at: string | null; status: string; n_rows: number | null; message: string | null } | null
  total: { n: number; since: string | null }
  detectors: Record<DetectorId, { label: string; text: string }>; sensitivity: Record<Sensitivity, number>
  settings: { history_days: number; recent_days: number; reference_days: number; trend_days: number; keep_every: number }
}
export type ChangePreview = {
  days: number; covered_from: string | null
  levels: Record<Sensitivity, { count: number; examples: { title: string; every_days: number; detector: DetectorId }[] }>
}
export type Calibration = {
  days: number; computed_at: string
  rows: { detector: DetectorId; cut: number; fired: number; promised: number; ratio: number }[]
}
export type RankedNews = NewsItem & { score: number; why: string[]; similarity?: number; also?: { id: number; title: string; source: string; language: string | null; url: string | null }[] }
export type SeriesLink = { series: string; name: string; unit: string; r: number; lag_hours: number; text: string }

async function get<T>(path: string, params: Params = {}, signal?: AbortSignal): Promise<T> {
  const r = await fetch(`${path}${qs(params)}`, { signal })
  if (!r.ok) {
    let msg = `${r.status} ${r.statusText}`
    try {
      const body = await r.json()
      if (body?.detail) msg = String(body.detail)
    } catch { /* not JSON */ }
    throw new Error(msg)
  }
  return r.json() as Promise<T>
}

async function send<T>(method: 'PUT' | 'DELETE' | 'PATCH', path: string, body?: unknown): Promise<T> {
  const r = await fetch(path, { method, headers: { 'Content-Type': 'application/json' }, body: body === undefined ? undefined : JSON.stringify(body) })
  if (!r.ok) {
    let msg = `${r.status} ${r.statusText}`
    try {
      const b = await r.json()
      if (b?.detail) msg = typeof b.detail === 'string' ? b.detail : JSON.stringify(b.detail)
    } catch { /* not JSON */ }
    throw new Error(msg)
  }
  return r.json() as Promise<T>
}

async function post<T>(path: string, body: unknown): Promise<T> {
  const r = await fetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
  if (!r.ok) {
    let msg = `${r.status} ${r.statusText}`
    try {
      const b = await r.json()
      if (b?.detail) msg = typeof b.detail === 'string' ? b.detail : JSON.stringify(b.detail)
    } catch { /* not JSON */ }
    throw new Error(msg)
  }
  return r.json() as Promise<T>
}

const iso = (d: Date | string | undefined) => (d instanceof Date ? d.toISOString() : d)

export const api = {
  series: (signal?: AbortSignal) => get<{ categories: string[]; series: SeriesMeta[] }>('/api/series', {}, signal),
  latest: (ids: string[], signal?: AbortSignal) => get<Record<string, Latest>>('/api/latest', { ids: ids.join(',') }, signal),
  observations: (ids: string[], start: Date | string, end: Date | string, maxPoints = 3000, signal?: AbortSignal) =>
    get<ObservationsResp>('/api/observations', { ids: ids.join(','), start: iso(start), end: iso(end), max_points: maxPoints }, signal),
  events: (params: Params = {}, signal?: AbortSignal) => get<EventsResp>('/api/events', params, signal),
  event: (id: number | string, signal?: AbortSignal) => get<EventDetailResp>(`/api/events/${id}`, {}, signal),
  news: (params: Params = {}, signal?: AbortSignal) => get<{ items: NewsItem[]; next_before: string | null }>('/api/news', params, signal),
  newsSources: (signal?: AbortSignal) =>
    get<{ sources: { source: string; scope: string; n: number; last_published: string | null; last_fetched: string }[]; configured: { source: string; url: string; language: string; scope: string }[] }>('/api/news/sources', {}, signal),
  status: (signal?: AbortSignal) => get<StatusResp>('/api/status', {}, signal),
  aiStatus: (signal?: AbortSignal) => get<AiStatus>('/api/ai/status', {}, signal),
  aiStats: (signal?: AbortSignal) => get<AiStats>('/api/ai/stats', {}, signal),
  briefing: (id: number | string, signal?: AbortSignal) => get<{ briefing: Briefing; llm: LlmInfo }>(`/api/events/${id}/briefing`, {}, signal),
  writeBriefing: (id: number | string) => post<{ briefing: Briefing; llm: LlmInfo }>(`/api/events/${id}/briefing`, {}),
  chat: (messages: { role: 'user' | 'assistant'; content: string }[], role?: string, profileId?: string | null) =>
    post<ChatResp>('/api/chat', { messages, role: role || null, profile_id: profileId || null }),
  chatLogs: (signal?: AbortSignal) => get<{ items: { id: number; created_at: string; question: string; answer: string | null; error: string | null; ms: number; votes: number | null }[] }>('/api/chat/logs', { limit: 30 }, signal),
  feedback: (kind: 'news' | 'event_news' | 'briefing' | 'chat', targetId: number, rating: 1 | -1, contextId?: number, role?: string) =>
    post<{ id: number }>('/api/feedback', { kind, target_id: targetId, rating, context_id: contextId ?? null, role: role || null }),
  reviewQueue: (mode: string, signal?: AbortSignal) => get<{ items: ReviewItem[] }>('/api/review/queue', { mode, limit: 30 }, signal),
  saveLabel: (newsId: number, label: LabelIn) => post<{ ok: boolean }>(`/api/review/${newsId}`, label),
  options: (signal?: AbortSignal) =>
    get<{ kinds: Record<ItemKind, string>; options: Option[]; sensitivity: Record<string, number>; forecast_pairs: Record<string, string>; embeddings: boolean; llm: LlmInfo }>('/api/options', {}, signal),
  suggestProfile: (description: string) => post<Suggestion>('/api/profiles/suggest', { description }),
  createProfile: (p: ProfileIn) => post<{ id: string }>('/api/profiles', p),
  profile: (id: string, signal?: AbortSignal) => get<Profile>(`/api/profiles/${id}`, {}, signal),
  updateProfile: (id: string, p: ProfileIn) => send<{ id: string }>('PUT', `/api/profiles/${id}`, p),
  deleteProfile: (id: string) => send<{ deleted: boolean }>('DELETE', `/api/profiles/${id}`),
  backtest: (w: { series_id: string; minus_series: string | null; op: Op; level?: number | null; sensitivity?: string }) =>
    post<{ level: number | null; backtest: Backtest; sensitivity?: string }>('/api/watches/backtest', w),
  alerts: (id: string, unread = false, signal?: AbortSignal) => get<{ items: Alert[]; unread: number }>(`/api/profiles/${id}/alerts`, { unread: unread ? 'true' : undefined }, signal),
  readAlerts: (id: string, ids?: number[]) => post<{ updated: number }>(`/api/profiles/${id}/alerts/read`, { ids: ids ?? null }),
  rateAlert: (id: string, alertId: number, rating: 1 | -1 | 0) => post<{ ok: boolean }>(`/api/profiles/${id}/alerts/${alertId}/rating`, { rating }),
  findings: (p: { days?: number; detector?: string; min_every?: number; q?: string }, signal?: AbortSignal) =>
    get<FindingsResp>('/api/findings', { days: p.days ? String(p.days) : undefined, detector: p.detector || undefined,
      min_every: p.min_every !== undefined ? String(p.min_every) : undefined, q: p.q || undefined }, signal),
  findingsPreview: (body: { series: string[]; maybe: string[]; muted: string[] }) => post<ChangePreview>('/api/findings/preview', body),
  scanFindings: () => post<{ started: boolean; reason?: string }>('/api/findings/scan', {}),
  calibration: (signal?: AbortSignal) => get<Calibration>('/api/findings/calibration', {}, signal),
  profileNews: (id: string, days = 14, signal?: AbortSignal) => get<{ items: RankedNews[]; personalised: boolean; days: number }>(`/api/profiles/${id}/news`, { days, limit: 60 }, signal),
  conversations: (profileId: string, signal?: AbortSignal) => get<{ items: Conversation[] }>(`/api/profiles/${profileId}/conversations`, {}, signal),
  conversation: (profileId: string, id: string, signal?: AbortSignal) => get<ConversationFull>(`/api/profiles/${profileId}/conversations/${id}`, {}, signal),
  updateConversation: (profileId: string, id: string, patch: { title?: string; pinned?: boolean }) =>
    send<Conversation>('PATCH', `/api/profiles/${profileId}/conversations/${id}`, patch),
  deleteConversation: (profileId: string, id: string) => send<{ deleted: string }>('DELETE', `/api/profiles/${profileId}/conversations/${id}`),
  outages: (p: { zone?: string; state?: OutageState; fuel?: string; kind?: 'planned' | 'forced'; q?: string }, signal?: AbortSignal) =>
    get<OutagesResp>('/api/outages', { zone: p.zone || undefined, state: p.state, fuel: p.fuel || undefined, kind: p.kind, q: p.q || undefined }, signal),
  investigation: (profileId: string, alertId: number, signal?: AbortSignal) =>
    get<InvestigationResp>(`/api/profiles/${profileId}/alerts/${alertId}/investigation`, {}, signal),
  investigate: (profileId: string, alertId: number) => post<{ id: number; status: string }>(`/api/profiles/${profileId}/alerts/${alertId}/investigate`, {}),
  evidenceProducts: (signal?: AbortSignal) => get<{ items: { id: string; title: string; text: string }[] }>('/api/evidence/products', {}, signal),
  agents: (signal?: AbortSignal) => get<{ items: Agent[]; categories: string[] }>('/api/agents', {}, signal),
  createAgent: (a: AgentIn) => post<Agent>('/api/agents', a),
  updateAgent: (id: string, a: AgentIn) => send<Agent>('PUT', `/api/agents/${encodeURIComponent(id)}`, a),
  deleteAgent: (id: string) => send<{ deleted: boolean }>('DELETE', `/api/agents/${encodeURIComponent(id)}`),
  laya: (signal?: AbortSignal) => get<LayaResp>('/api/laya', {}, signal),
  setLayaMode: (mode: 'rules' | 'shadow' | 'live') => post<{ mode: string }>('/api/laya/mode', { mode }),
  layaDecisions: (queue: boolean, signal?: AbortSignal) => get<{ items: LayaDecisionRow[] }>('/api/laya/decisions', { queue: queue ? 'true' : undefined, limit: 60 }, signal),
  layaDecision: (id: number, signal?: AbortSignal) => get<LayaDecisionFull>(`/api/laya/decisions/${id}`, {}, signal),
  layaLabel: (id: number, body: { important: boolean; agents: PlanItem[]; reason: string | null }) => post<{ ok: boolean }>(`/api/laya/decisions/${id}/label`, body),
  pipeline: (show: PipelineShow, signal?: AbortSignal) => get<PipelineList>('/api/pipeline', { show, limit: 80 }, signal),
  pipelineTrace: (id: number, signal?: AbortSignal) => get<PipelineTrace>(`/api/pipeline/${id}`, {}, signal),
  pipelineRerun: (id: number) => post<{ id: number; important: boolean; investigation_id: number | null }>(`/api/pipeline/${id}/rerun`, {}),
  pipelineInvestigate: (id: number) => post<{ investigation_id: number }>(`/api/pipeline/${id}/investigate`, {}),
  pipelineNews: (show: NewsPipelineShow, signal?: AbortSignal) => get<NewsPipelineList>('/api/pipeline/news', { show, limit: 80 }, signal),
  pipelineNewsTrace: (id: number, signal?: AbortSignal) => get<NewsPipelineTrace>(`/api/pipeline/news/${id}`, {}, signal),
  pipelineNewsRerun: (id: number) => post<{ id: number; inspect: boolean; investigation_id: number | null }>(`/api/pipeline/news/${id}/rerun`, {}),
  pipelineNewsInvestigate: (id: number) => post<{ investigation_id: number }>(`/api/pipeline/news/${id}/investigate`, {}),
  setLayaNewsMode: (mode: 'off' | 'shadow' | 'live') => post<{ mode: string }>('/api/laya/news-mode', { mode }),
  layaRetry: (id: number) => post<{ answer: { important: boolean; score: number; reason: string; agents: PlanItem[] }; raw: string; latency_ms: number }>(`/api/laya/decisions/${id}/retry`, {}),
  seriesLinks: (seriesId: string, signal?: AbortSignal) => get<{ series: string; links: SeriesLink[]; method: string }>(`/api/series/${encodeURIComponent(seriesId)}/links`, {}, signal),
}

export function csvUrl(ids: string[], start: Date, end: Date): string {
  return `/api/observations.csv${qs({ ids: ids.join(','), start: start.toISOString(), end: end.toISOString() })}`
}
