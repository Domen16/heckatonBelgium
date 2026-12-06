import { useState } from 'react'
import { Link } from 'react-router-dom'
import { api, type Alert } from '../api'
import { BellRing, CheckCircle2, Newspaper, ThumbsDown, ThumbsUp, Zap } from 'lucide-react'
import { Badge, Card, ErrorNote } from '../components/ui'
import { fmtAgo, fmtDayTime } from '../format'
import { usePoll } from '../hooks'
import { useProfileId } from '../profile'

const KINDS: { key: Alert['kind'] | ''; label: string }[] = [
  { key: '', label: 'All' }, { key: 'watch', label: 'My alert levels' }, { key: 'event', label: 'Anomaly events' }, { key: 'news', label: 'News' },
]
const KIND_BADGE: Record<Alert['kind'], { kind: 'serious' | 'warning' | 'neutral'; label: string }> = {
  watch: { kind: 'serious', label: 'Level crossed' }, event: { kind: 'warning', label: 'Anomaly' }, news: { kind: 'neutral', label: 'News' },
}

function explorerLink(a: Alert): string {
  const pad = 6 * 3600 * 1000
  const s = a.ts_start ? new Date(new Date(a.ts_start).getTime() - pad).toISOString() : ''
  const e = a.ts_end ? new Date(new Date(a.ts_end).getTime() + pad).toISOString() : ''
  const ids = [a.series_id, a.minus_series].filter(Boolean).join(',')
  return `/explore?ids=${encodeURIComponent(ids)}&range=custom&from=${encodeURIComponent(s)}&to=${encodeURIComponent(e)}`
}

function AlertRow({ a, profileId, onChange }: { a: Alert; profileId: string; onChange: () => void }) {
  const [rating, setRating] = useState(a.rating)
  const rate = async (r: 1 | -1) => {
    const next = rating === r ? 0 : r
    setRating(next || null)
    await api.rateAlert(profileId, a.id, next)
    onChange()
  }
  const b = KIND_BADGE[a.kind]
  const title = a.kind === 'news' && a.url
    ? <a className="title" href={a.url} target="_blank" rel="noreferrer noopener" onClick={() => api.readAlerts(profileId, [a.id])}>{a.title}</a>
    : a.kind === 'event' && a.event_id
      ? <Link className="title" to={`/events/${a.event_id}`} onClick={() => api.readAlerts(profileId, [a.id])}>{a.title}</Link>
      : <Link className="title" to={explorerLink(a)} onClick={() => api.readAlerts(profileId, [a.id])}>{a.title}</Link>
  const Icon = a.kind === 'watch' ? BellRing : a.kind === 'event' ? Zap : Newspaper
  return (
    <li className="alert-item" style={{ opacity: a.read_at ? 0.78 : 1 }}>
      <span className="ico"><Icon /></span>
      <div className="body">
      <div className="row" style={{ gap: 8, alignItems: 'baseline', flexWrap: 'wrap' }}>
        {!a.read_at && <span className="unread-dot" aria-label="unread" />}
        {title}
        <Badge kind={b.kind}>{b.label}</Badge>
      </div>
      <div className="meta">
        {a.ts_start && <span>{fmtDayTime(a.ts_start)}</span>}
        {a.detail && <span>· {a.detail}</span>}
      </div>
      {a.why && <div className="meta"><span>Why you see this: {a.why}</span></div>}
      <div className="row" style={{ gap: 6, marginTop: 4 }}>
        <span className="thumbs">
          <button className={`btn tiny ${rating === 1 ? 'primary' : ''}`} onClick={() => rate(1)} aria-pressed={rating === 1}><ThumbsUp /> Useful</button>
          <button className={`btn tiny ${rating === -1 ? 'primary' : ''}`} onClick={() => rate(-1)} aria-pressed={rating === -1}><ThumbsDown /> Not for me</button>
        </span>
        {a.kind === 'event' && a.event_id && <Link className="small" to={`/events/${a.event_id}`}>Briefing</Link>}
      </div>
      </div>
    </li>
  )
}

export default function Inbox() {
  const profileId = useProfileId()
  const [kind, setKind] = useState<Alert['kind'] | ''>('')
  const alerts = usePoll((s) => (profileId ? api.alerts(profileId, false, s) : Promise.resolve(null)), [profileId], 60000)
  if (!profileId) {
    return (
      <Card title="Inbox">
        <p>Your inbox collects alerts for your own setup: graphs crossing your levels, anomaly events and news that fits your work.</p>
        <Link className="btn primary" to="/me">Set up my profile</Link>
      </Card>
    )
  }
  const items = (alerts.data?.items ?? []).filter((a) => !kind || a.kind === kind)
  const readAll = async () => { await api.readAlerts(profileId); alerts.refresh() }
  return (
    <>
      <div className="page-head">
        <div>
          <h1>Inbox</h1>
          <p>Alerts for your setup, newest first. “Useful” and “Not for me” on news move your ranking (no model is retrained); on alert levels it tells you when a level is too low. Change what you follow in <Link to="/me">My setup</Link>.</p>
        </div>
      </div>
      <div className="toolbar">
        {KINDS.map((x) => <span key={x.key} className={`chip ${kind === x.key ? 'on' : ''}`} role="button" tabIndex={0} onClick={() => setKind(x.key)}>{x.label}</span>)}
        <span className="spacer" style={{ flex: 1 }} />
        {alerts.data && alerts.data.unread > 0 && <button className="btn" onClick={readAll}>Mark all {alerts.data.unread} as read</button>}
      </div>
      <ErrorNote error={alerts.error} />
      <Card title={`${items.length} alerts`} right={alerts.updatedAt ? <span className="small muted">updated {fmtAgo(new Date(alerts.updatedAt).toISOString())}</span> : undefined}>
        {items.length === 0 && !alerts.loading && <div className="empty-state"><CheckCircle2 /><b>Nothing here yet</b>New profiles get the last few days within a minute; after that, alerts arrive as data and news come in.</div>}
        <ul className="list">{items.map((a) => <AlertRow key={a.id} a={a} profileId={profileId} onChange={() => undefined} />)}</ul>
      </Card>
    </>
  )
}
