import { useMemo, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import {
  ArrowRight, ArrowUpRight, BellRing, CheckCircle2, GitBranch, Inbox as InboxIcon, LineChart, Newspaper, Search, Sparkles,
  TrendingUp, X, Zap,
} from 'lucide-react'
import { api, type Alert, type Latest, type ProfileItem, type SeriesData, type Watch } from '../api'
import { daySpan, detectorIcon, Rarity } from '../components/Changes'
import TimeChart from '../components/TimeChart'
import { Badge, ErrorNote, SeverityBadge } from '../components/ui'
import { digitsFor, fmtAgo, fmtDayTime, fmtNum } from '../format'
import { useNow, usePoll } from '../hooks'
import { tracked, useProfile } from '../profile'
import { slotColor, useThemeVersion } from '../theme'

/** Shown before a colleague has a profile (or when they follow no graphs). */
const DEFAULT_SERIES = ['be.imbalance.price', 'be.imbalance.si', 'be.price.da', 'be.wind.measured', 'be.solar.measured', 'be.load.measured']
const RANGES = [
  { key: '24h', label: '24 h', hours: 24 },
  { key: '7d', label: '7 days', hours: 24 * 7 },
  { key: '30d', label: '30 days', hours: 24 * 30 },
] as const

function greeting(now: number): string {
  const h = Number(new Intl.DateTimeFormat('en-GB', { timeZone: 'Europe/Brussels', hour: 'numeric', hour12: false }).format(now))
  return h < 5 ? 'Good evening' : h < 12 ? 'Good morning' : h < 18 ? 'Good afternoon' : 'Good evening'
}
const today = (now: number) => new Intl.DateTimeFormat('en-GB', { timeZone: 'Europe/Brussels', weekday: 'long', day: 'numeric', month: 'long' }).format(now)

/** Levels of a watch as reference lines. */
function levels(w: Watch): { value: number; label: string }[] {
  if (w.minus_series) return []
  if (w.op === 'outside') return [{ value: Math.abs(w.level), label: 'your level' }, { value: -Math.abs(w.level), label: 'your level' }]
  return [{ value: w.level, label: 'your level' }]
}
function beyond(w: Watch, v: number): boolean {
  return w.op === 'above' ? v > w.level : w.op === 'below' ? v < w.level : Math.abs(v) > Math.abs(w.level)
}

function Sparkline({ d, color }: { d: SeriesData | undefined; color: string }) {
  if (!d || d.v.length < 2) return <div className="spark" />
  const vs = d.v.filter((x) => x !== null && Number.isFinite(x))
  const min = Math.min(...vs)
  const max = Math.max(...vs)
  const t0 = d.t[0]
  const t1 = d.t[d.t.length - 1]
  const W = 200
  const H = 34
  const x = (t: number) => ((t - t0) / (t1 - t0 || 1)) * W
  const y = (v: number) => H - 2 - ((v - min) / (max - min || 1)) * (H - 4)
  const path = d.t.map((t, i) => `${i ? 'L' : 'M'}${x(t).toFixed(1)},${y(d.v[i]).toFixed(1)}`).join('')
  return (
    <svg className="spark" viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" aria-hidden>
      <path d={path} fill="none" stroke={color} strokeWidth={1.5} vectorEffect="non-scaling-stroke" strokeLinejoin="round" />
    </svg>
  )
}

function StatTile({ id, latest, day, watch, color }: { id: string; latest: Latest | undefined; day: SeriesData | undefined; watch?: Watch; color: string }) {
  const now = useNow(30000)
  const digits = digitsFor(latest?.unit)
  const first = day?.v.find((x) => x !== null && Number.isFinite(x))
  const delta = latest && first !== undefined ? latest.value - first : null
  const over = watch && latest ? beyond(watch, latest.value) : false
  return (
    <Link className="tile" to={`/explore?ids=${encodeURIComponent(id)}`} title="Open in Explorer">
      <div className="tile-label">{latest?.name ?? id}</div>
      <div className="tile-value">
        {latest ? fmtNum(latest.value, digits) : <span className="skeleton" style={{ display: 'inline-block', width: 90, height: 26 }} />}
        {latest && <span className="unit">{latest.unit}</span>}
      </div>
      <div className="tile-meta">
        {delta !== null && <span className="delta">{delta >= 0 ? '+' : ''}{fmtNum(delta, digits)}</span>}
        {delta !== null && <span className="faint">vs 24 h ago</span>}
        {latest && <span className="faint">· {fmtAgo(latest.ts, now)}</span>}
      </div>
      <Sparkline d={day} color={color} />
      {watch && (
        <div className="tile-meta" style={{ marginTop: 4 }}>
          {over
            ? <Badge kind="serious">Beyond your level</Badge>
            : <span className="faint">Your level {watch.op === 'outside' ? '±' : watch.op === 'above' ? '>' : '<'}{fmtNum(Math.abs(watch.level), digits)}</span>}
        </div>
      )}
    </Link>
  )
}

const ALERT_ICON: Record<Exclude<Alert['kind'], 'change'>, typeof BellRing> = { watch: BellRing, event: Zap, news: Newspaper }

function AlertsCard({ profileId }: { profileId: string }) {
  const now = useNow(60000)
  const a = usePoll((s) => api.alerts(profileId, false, s), [profileId], 60000)
  const items = (a.data?.items ?? []).slice(0, 6)
  return (
    <section className="card">
      <div className="card-head">
        <h2><InboxIcon /> Your inbox</h2>
        <Link to="/inbox" className="small">{a.data?.unread ? `${a.data.unread} unread` : 'Open'} <ArrowRight size={12} /></Link>
      </div>
      <ErrorNote error={a.error} />
      {items.length === 0 && !a.loading && (
        <div className="empty-state"><CheckCircle2 /><b>All quiet</b>New alerts appear here as data and news come in.</div>
      )}
      <ul className="list">
        {items.map((x) => {
          const Icon = x.kind === 'change' ? detectorIcon(x.detector, x.direction ?? 1) : ALERT_ICON[x.kind]
          const to = x.kind === 'event' && x.event_id ? `/events/${x.event_id}` : x.kind === 'news' && x.url ? x.url : '/inbox'
          const ext = to.startsWith('http')
          return (
            <li key={x.id} className="alert-item">
              <span className="ico"><Icon /></span>
              <div className="body">
                {ext
                  ? <a className="title" href={to} target="_blank" rel="noreferrer noopener" onClick={() => api.readAlerts(profileId, [x.id])}>{x.title}</a>
                  : <Link className="title" to={to} onClick={() => api.readAlerts(profileId, [x.id])}>{x.title}</Link>}
                <div className="meta">
                  {!x.read_at && <span className="unread-dot" aria-label="unread" />}
                  {x.kind === 'change' && x.every_days != null
                    ? <><span>{daySpan(x.day_from, x.day_to)}</span><Rarity every={x.every_days} beyond={x.beyond} history={x.history_days} /></>
                    : <span>{fmtAgo(x.ts_start ?? x.created_at, now)}</span>}
                  {x.why && x.kind !== 'change' && <span>· {x.why}</span>}
                </div>
              </div>
            </li>
          )
        })}
      </ul>
    </section>
  )
}

function NewsCard({ profileId }: { profileId: string | null }) {
  const now = useNow(60000)
  const n = usePoll((s) => (profileId ? api.profileNews(profileId, 7, s) : api.news({ limit: 6 }, s).then((r) => ({ items: r.items.map((i) => ({ ...i, score: 0, why: [] as string[] })), personalised: false, days: 7 }))), [profileId], 300000)
  const items = (n.data?.items ?? []).slice(0, 6)
  return (
    <section className="card">
      <div className="card-head">
        <h2><Newspaper /> {n.data?.personalised ? 'News for you' : 'Latest news'}</h2>
        <Link to="/news" className="small">All news <ArrowRight size={12} /></Link>
      </div>
      <ErrorNote error={n.error} />
      {n.loading && !n.data && <div className="skeleton" style={{ height: 120 }} />}
      <ul className="list">
        {items.map((x) => (
          <li key={x.id}>
            {x.url ? <a className="title" href={x.url} target="_blank" rel="noreferrer noopener">{x.title}</a> : <span className="title">{x.title}</span>}
            <div className="meta">
              <span>{x.source}</span>
              <span>· {x.published_at ? fmtAgo(x.published_at, now) : 'no date'}</span>
              {x.why.slice(0, 2).map((w) => <span key={w} className="tag muted">{w}</span>)}
            </div>
          </li>
        ))}
      </ul>
    </section>
  )
}

function EventsCard({ rules }: { rules: string[] }) {
  const ev = usePoll((s) => api.events({ limit: 5, rule: rules.length ? rules.join(',') : undefined, severity: 'serious,critical' }, s), [rules.join(',')], 120000)
  const items = ev.data?.events ?? []
  return (
    <section className="card">
      <div className="card-head">
        <h2><Zap /> {rules.length ? 'Events on your rules' : 'Recent events'}</h2>
        <Link to="/events" className="small">All events <ArrowRight size={12} /></Link>
      </div>
      <ErrorNote error={ev.error} />
      {items.length === 0 && !ev.loading && <div className="empty-state"><CheckCircle2 /><b>No serious events</b>Nothing beyond the rules you follow lately.</div>}
      <ul className="list">
        {items.map((e) => (
          <li key={e.id}>
            <div className="row" style={{ justifyContent: 'space-between', flexWrap: 'nowrap', alignItems: 'flex-start' }}>
              <Link to={`/events/${e.id}`} className="title">{e.title}</Link>
              <SeverityBadge severity={e.severity} />
            </div>
            <div className="meta"><span>{fmtDayTime(e.ts_start)}</span><span>· {e.series_name ?? e.series_id}</span></div>
          </li>
        ))}
      </ul>
    </section>
  )
}

export default function Home() {
  const nav = useNavigate()
  const [params, setParams] = useSearchParams()
  const { id: profileId, profile } = useProfile()
  const now = useNow(60000)
  const theme = useThemeVersion()
  const [range, setRange] = useState<(typeof RANGES)[number]['key']>('7d')
  const [q, setQ] = useState('')

  const mine = tracked(profile, 'series')
  const ids = useMemo(() => (mine.length ? mine : DEFAULT_SERIES).slice(0, 8), [mine.join(',')]) // eslint-disable-line react-hooks/exhaustive-deps
  const watchFor = useMemo(() => {
    const m: Record<string, Watch> = {}
    for (const w of profile?.watches ?? []) if (w.enabled && !w.minus_series && !m[w.series_id]) m[w.series_id] = w
    return m
  }, [profile])
  const missWatch = useMemo(() => {
    const m: Record<string, Watch> = {}
    for (const w of profile?.watches ?? []) if (w.enabled && w.minus_series && !m[w.series_id]) m[w.series_id] = w
    return m
  }, [profile])
  const labelOf = (id: string) => profile?.items.find((i: ProfileItem) => i.kind === 'series' && i.key === id)?.label ?? id

  const latest = usePoll((s) => api.latest(ids, s), [ids.join(',')], 60000)
  const day = usePoll((s) => api.observations(ids, new Date(Date.now() - 24 * 3600e3), new Date(), 96, s), [ids.join(',')], 300000)
  const hours = RANGES.find((r) => r.key === range)!.hours
  const charts = usePoll((s) => api.observations(ids, new Date(Date.now() - hours * 3600e3), new Date(), 720, s), [ids.join(','), hours], 300000)

  const ask = (text: string) => { if (text.trim()) nav('/ask', { state: { q: text.trim() } }) }
  const first = ids[0]
  const anyWatch = profile?.watches.find((w) => w.enabled)
  const prompts = [
    profile ? 'What did I miss since yesterday?' : 'What happened in the Belgian market today?',
    `Plot ${(latest.data?.[first]?.name ?? labelOf(first)).toLowerCase()} over the last 7 days`,
    anyWatch ? `How often did ${(latest.data?.[anyWatch.series_id]?.name ?? labelOf(anyWatch.series_id)).toLowerCase()} cross my level this month?` : 'How often were day-ahead prices negative this month?',
    'Explain how the imbalance price is set, as a flowchart',
  ]
  const color = slotColor(1)
  void theme

  return (
    <>
      {params.get('welcome') === '1' && (
        <div className="notice accent row" style={{ marginBottom: 18, justifyContent: 'space-between', flexWrap: 'nowrap' }}>
          <span><b>Your setup is saved.</b> Your inbox fills with the last few days of matching alerts within a minute. Change anything in <Link to="/me">My setup</Link>.</span>
          <button className="icon-btn" aria-label="Dismiss" onClick={() => { params.delete('welcome'); setParams(params, { replace: true }) }}><X /></button>
        </div>
      )}
      <div className="hello">
        <div>
          <h1>{greeting(now)}</h1>
          <p>{today(now)}{profile ? <> · Your view as <b>{profile.label}</b></> : ' · The Belgian power market at a glance'}</p>
        </div>
        {!profile && <Link className="btn primary" to="/welcome"><Sparkles /> Personalise in one minute</Link>}
      </div>

      <form className="askbar" onSubmit={(e) => { e.preventDefault(); ask(q) }}>
        <Search className="lead" />
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Ask about prices, balancing, renewables or the news…" aria-label="Ask a question" />
        <button className="btn primary" type="submit" disabled={!q.trim()}>Ask <ArrowRight /></button>
      </form>
      <div className="prompt-row">
        {prompts.map((p, i) => (
          <button key={p} className="chip" onClick={() => ask(p)}>
            {[<Sparkles key="a" />, <LineChart key="b" />, <TrendingUp key="c" />, <GitBranch key="d" />][i]} {p}
          </button>
        ))}
      </div>

      <div className="section-title" style={{ marginTop: 0 }}>
        <h2>{profile && mine.length ? 'Your graphs now' : 'Market now'}</h2>
        <Link to={`/explore?ids=${encodeURIComponent(ids.join(','))}`}>Open in Explorer <ArrowUpRight size={12} /></Link>
      </div>
      <ErrorNote error={latest.error} />
      <div className="grid tiles">
        {ids.slice(0, 4).map((id) => (
          <StatTile key={id} id={id} latest={latest.data?.[id]} day={day.data?.series[id]} watch={watchFor[id]} color={color} />
        ))}
      </div>

      <div className="grid home">
        <div style={{ minWidth: 0 }}>
          <div className="section-title" style={{ marginTop: 8 }}>
            <h2>Trends</h2>
            <span className="seg" role="group" aria-label="Time range">
              {RANGES.map((r) => <button key={r.key} className={range === r.key ? 'on' : ''} onClick={() => setRange(r.key)}>{r.label}</button>)}
            </span>
          </div>
          <ErrorNote error={charts.error} />
          <div className="grid" style={{ gridTemplateColumns: 'repeat(auto-fit, minmax(min(420px, 100%), 1fr))' }}>
            {ids.slice(0, 6).map((id) => {
              const l = latest.data?.[id]
              const w = watchFor[id]
              const unit = l?.unit ?? ''
              return (
                <section key={id} className="card chart-card">
                  <div className="card-head">
                    <h2>{l?.name ?? labelOf(id)}</h2>
                    <span className="unit">{unit}</span>
                  </div>
                  <div className="sub">
                    {w ? 'Dashed: your alert level' : missWatch[id]
                      ? `Your alert: measured minus day-ahead forecast beyond ${missWatch[id].op === 'outside' ? '±' : missWatch[id].op === 'above' ? '+' : '−'}${fmtNum(Math.abs(missWatch[id].level), digitsFor(unit))} ${unit}`
                      : 'Last ' + RANGES.find((r) => r.key === range)!.label}
                  </div>
                  <TimeChart height={190} unit={unit} digits={digitsFor(unit)}
                    lines={[{ id, label: l?.name ?? labelOf(id), color, data: charts.data?.series[id], step: id.includes('price') }]}
                    refLines={w ? levels(w) : undefined} zeroLine={unit.includes('€') || id.includes('imbalance')} nowLine
                    emptyText={charts.loading ? 'Loading…' : 'No data in this range'} />
                </section>
              )
            })}
          </div>
        </div>
        <div className="stack" style={{ minWidth: 0, marginTop: 8 }}>
          {profileId && profile ? <AlertsCard profileId={profileId} /> : (
            <section className="card">
              <div className="card-head"><h2><InboxIcon /> Your inbox</h2></div>
              <div className="empty-state"><Sparkles /><b>Alerts that fit your work</b>Describe your role and get alerts on your own levels, the events you care about and news that fits.<div style={{ marginTop: 12 }}><Link className="btn primary" to="/welcome">Set up my profile</Link></div></div>
            </section>
          )}
          <NewsCard profileId={profile ? profileId : null} />
          <EventsCard rules={tracked(profile, 'rule')} />
        </div>
      </div>
    </>
  )
}
