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

export type NewsItem = {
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
}

export function csvUrl(ids: string[], start: Date, end: Date): string {
  return `/api/observations.csv${qs({ ids: ids.join(','), start: start.toISOString(), end: end.toISOString() })}`
}
