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

export type ChatResp = {
  id: number
  answer: string | null
  sources: ChatSource[]
  steps: { tool: string; args: Record<string, unknown>; ms: number; ok: boolean; summary: string }[]
  checks: { citations: number; unknown_markers_removed: number[]; sentences_with_numbers_without_source: string[]; ok: boolean } | null
  provider: string | null
  model: string | null
  error: string | null
  ms: number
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
  chat: (messages: { role: 'user' | 'assistant'; content: string }[], role?: string) => post<ChatResp>('/api/chat', { messages, role: role || null }),
  chatLogs: (signal?: AbortSignal) => get<{ items: { id: number; created_at: string; question: string; answer: string | null; error: string | null; ms: number; votes: number | null }[] }>('/api/chat/logs', { limit: 30 }, signal),
  feedback: (kind: 'news' | 'event_news' | 'briefing' | 'chat', targetId: number, rating: 1 | -1, contextId?: number, role?: string) =>
    post<{ id: number }>('/api/feedback', { kind, target_id: targetId, rating, context_id: contextId ?? null, role: role || null }),
  reviewQueue: (mode: string, signal?: AbortSignal) => get<{ items: ReviewItem[] }>('/api/review/queue', { mode, limit: 30 }, signal),
  saveLabel: (newsId: number, label: LabelIn) => post<{ ok: boolean }>(`/api/review/${newsId}`, label),
}

export function csvUrl(ids: string[], start: Date, end: Date): string {
  return `/api/observations.csv${qs({ ids: ids.join(','), start: start.toISOString(), end: end.toISOString() })}`
}
