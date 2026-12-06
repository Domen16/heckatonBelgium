import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, type Alert } from '../api'
import { BellRing, CheckCircle2, ChevronDown, Newspaper, ThumbsDown, ThumbsUp, Zap } from 'lucide-react'
import { Badge, Card, ErrorNote } from '../components/ui'
import { ChangeDetails, daySpan, DETECTOR_LABEL, detectorIcon, explorerFor, Rarity } from '../components/Changes'
import { fmtAgo, fmtDayTime } from '../format'
import { usePoll } from '../hooks'
import { useProfileId } from '../profile'

const KINDS: { key: Alert['kind'] | ''; label: string }[] = [
  { key: '', label: 'All' }, { key: 'change', label: 'Changes' }, { key: 'watch', label: 'My alert levels' },
  { key: 'event', label: 'Anomaly events' }, { key: 'news', label: 'News' },
]
const KIND_BADGE: Record<Exclude<Alert['kind'], 'change'>, { kind: 'serious' | 'warning' | 'neutral'; label: string }> = {
  watch: { kind: 'serious', label: 'Level crossed' }, event: { kind: 'warning', label: 'Anomaly' }, news: { kind: 'neutral', label: 'News' },
}

function AlertRow({ a, profileId, open, onToggle }: { a: Alert; profileId: string; open: boolean; onToggle: () => void }) {
  const [rating, setRating] = useState(a.rating)
  const [read, setRead] = useState(!!a.read_at)
  const markRead = () => { if (!read) { setRead(true); api.readAlerts(profileId, [a.id]) } }
  const rate = async (r: 1 | -1) => {
    const next = rating === r ? 0 : r
    setRating(next || null)
    setRead(true)
    await api.rateAlert(profileId, a.id, next)
  }
  const change = a.kind === 'change'
  const Icon = change ? detectorIcon(a.detector, a.direction ?? 1) : a.kind === 'watch' ? BellRing : a.kind === 'event' ? Zap : Newspaper
  const title = change
    ? <button className="title linklike" onClick={() => { onToggle(); markRead() }} aria-expanded={open}>{a.title}</button>
    : a.kind === 'news' && a.url
      ? <a className="title" href={a.url} target="_blank" rel="noreferrer noopener" onClick={markRead}>{a.title}</a>
      : a.kind === 'event' && a.event_id
        ? <Link className="title" to={`/events/${a.event_id}`} onClick={markRead}>{a.title}</Link>
        : <Link className="title" to={explorerFor([a.series_id, a.minus_series], a.ts_start, a.ts_end)} onClick={markRead}>{a.title}</Link>
  const grouped = (a.group ?? []).filter((g) => g.id !== a.finding_id).length
  const badge = a.kind !== 'change' ? KIND_BADGE[a.kind] : null
  return (
    <li className={`alert-item ${change ? 'change' : ''} ${open ? 'open' : ''}`} style={{ opacity: read && !open ? 0.8 : 1 }}>
      <span className="ico"><Icon /></span>
      <div className="body">
        <div className="row" style={{ gap: 8, alignItems: 'baseline', flexWrap: 'wrap' }}>
          {!read && <span className="unread-dot" aria-label="unread" />}
          {title}
        </div>
        <div className="meta">
          {change
            ? <>
                <span>{DETECTOR_LABEL[a.detector ?? 'shift']}</span>
                <span>· {daySpan(a.day_from, a.day_to)}</span>
                {a.every_days != null && <Rarity every={a.every_days} beyond={a.beyond} history={a.history_days} />}
                {grouped > 0 && <span>· {grouped} related change{grouped === 1 ? '' : 's'}</span>}
              </>
            : <>
                {badge && <Badge kind={badge.kind}>{badge.label}</Badge>}
                {a.ts_start && <span>{fmtDayTime(a.ts_start)}</span>}
                {a.detail && <span>· {a.detail}</span>}
              </>}
        </div>
        {a.why && <div className="meta"><span>Why you see this: {a.why}</span></div>}
        {change && open && <ChangeDetails a={a} />}
        <div className="row" style={{ gap: 6, marginTop: 6 }}>
          <span className="thumbs">
            <button className={`btn tiny ${rating === 1 ? 'primary' : ''}`} onClick={() => rate(1)} aria-pressed={rating === 1}><ThumbsUp /> Useful</button>
            <button className={`btn tiny ${rating === -1 ? 'primary' : ''}`} onClick={() => rate(-1)} aria-pressed={rating === -1}><ThumbsDown /> Not for me</button>
          </span>
          {change && (
            <button className="btn tiny ghost" onClick={() => { onToggle(); markRead() }} aria-expanded={open}>
              <ChevronDown style={{ transform: open ? 'rotate(180deg)' : undefined, transition: 'transform .15s' }} /> {open ? 'Less' : 'Chart and context'}
            </button>
          )}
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
  const [openIds, setOpen] = useState<Set<number> | null>(null)
  const all = alerts.data?.items ?? []
  // The newest unread change opens by itself: the chart is the fastest way to see what moved.
  const firstChange = useMemo(() => all.find((a) => a.kind === 'change' && !a.read_at)?.id, [all])
  const opened = openIds ?? new Set(firstChange ? [firstChange] : [])
  const toggle = (id: number) => { const n = new Set(opened); if (n.has(id)) n.delete(id); else n.add(id); setOpen(n) }

  if (!profileId) {
    return (
      <Card title="Inbox">
        <p>Your inbox collects alerts for your own setup: changes in the graphs you follow, levels crossed, anomaly events and news that fits your work.</p>
        <Link className="btn primary" to="/welcome">Set up my profile</Link>
      </Card>
    )
  }
  const items = all.filter((a) => !kind || a.kind === kind)
  const counts = all.reduce<Record<string, number>>((m, a) => ({ ...m, [a.kind]: (m[a.kind] ?? 0) + 1 }), {})
  const readAll = async () => { await api.readAlerts(profileId); alerts.refresh() }
  return (
    <>
      <div className="page-head">
        <div>
          <h1>Inbox</h1>
          <p>Changes in the graphs you follow, the levels you set, anomaly events and news that fits your work. “Useful” and “Not for me” tune what reaches you: on changes they raise or lower the bar for that kind of change on that graph. Change what you follow and how often you hear about it in <Link to="/me">My setup</Link>.</p>
        </div>
      </div>
      <div className="toolbar">
        {KINDS.map((x) => (
          <span key={x.key} className={`chip ${kind === x.key ? 'on' : ''}`} role="button" tabIndex={0} onClick={() => setKind(x.key)}>
            {x.label}{x.key && counts[x.key] ? <span className="muted"> {counts[x.key]}</span> : null}
          </span>
        ))}
        <span className="spacer" style={{ flex: 1 }} />
        {alerts.data && alerts.data.unread > 0 && <button className="btn" onClick={readAll}>Mark all {alerts.data.unread} as read</button>}
      </div>
      <ErrorNote error={alerts.error} />
      <Card title={`${items.length} alerts`} right={alerts.updatedAt ? <span className="small muted">updated {fmtAgo(new Date(alerts.updatedAt).toISOString())}</span> : undefined}>
        {items.length === 0 && !alerts.loading && <div className="empty-state"><CheckCircle2 /><b>Nothing here yet</b>New profiles get the last few days within a minute; after that, alerts arrive as data and news come in.</div>}
        <ul className="list">{items.map((a) => <AlertRow key={a.id} a={a} profileId={profileId} open={opened.has(a.id)} onToggle={() => toggle(a.id)} />)}</ul>
      </Card>
    </>
  )
}
