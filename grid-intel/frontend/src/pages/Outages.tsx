/* Power plant outages reported on the ENTSO-E Transparency Platform (REMIT), for Belgium and its neighbours:
   what is unavailable now, the hourly unavailable capacity (past 30 days, planned for the next 60), and every report. */
import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { CalendarClock, CheckCircle2, Factory, Search } from 'lucide-react'
import { api, type Outage, type OutageState } from '../api'
import TimeChart from '../components/TimeChart'
import { Badge, Card, ErrorNote } from '../components/ui'
import { fmtAgo, fmtDayTimeY, fmtNum, fmtSpan } from '../format'
import { useNow, usePoll } from '../hooks'
import { slotColor } from '../theme'

const ZONE_LABEL: Record<string, string> = { BE: 'Belgium', FR: 'France', NL: 'Netherlands', 'DE-LU': 'Germany-Lux.' }
const STATES: { key: OutageState; label: string }[] = [
  { key: 'now', label: 'Now' }, { key: 'upcoming', label: 'Coming up (30 days)' }, { key: 'recent', label: 'Ended (14 days)' },
]
const DAY = 86400000

function explorerLink(zone: string, from: string, to: string): string {
  const z = zone.toLowerCase()
  const s = new Date(new Date(from).getTime() - 7 * DAY).toISOString()
  const e = new Date(Math.min(new Date(to).getTime() + 7 * DAY, Date.now() + 60 * DAY)).toISOString()
  return `/explore?ids=${encodeURIComponent(`${z}.outage.total,${z}.outage.forced`)}&range=custom&from=${encodeURIComponent(s)}&to=${encodeURIComponent(e)}`
}

function OutageRow({ o, now }: { o: Outage; now: number }) {
  const [open, setOpen] = useState(false)
  const start = new Date(o.start).getTime()
  const end = new Date(o.end).getTime()
  const open_ended = end > now + 5 * 365 * DAY   // closures are reported with an end date like 31 Dec 2099
  const dur = fmtSpan(Math.max(0, (end - start) / 1000))
  const partial = o.nominal_mw != null && o.unavailable_mw < o.nominal_mw - 1
  const reason = o.reason ?? ''
  return (
    <li className="outage-row">
      <span className="ico"><Factory /></span>
      <div className="body">
        <div className="row" style={{ gap: 8, alignItems: 'baseline', flexWrap: 'wrap' }}>
          <b className="title">{o.unit ?? o.plant}</b>
          {o.plant && o.plant !== o.unit && <span className="muted small">{o.plant}</span>}
        </div>
        <div className="meta">
          <Badge kind={o.kind === 'forced' ? 'warning' : 'neutral'}>{o.kind === 'forced' ? 'Unplanned' : 'Planned'}</Badge>
          <span>{o.fuel}</span>
          <span>· <b>{fmtNum(o.unavailable_mw)} MW</b>{partial ? ` of ${fmtNum(o.nominal_mw)} MW` : ''} unavailable</span>
          <span>· {open_ended ? `since ${fmtDayTimeY(o.start)}, no end date (closure or until further notice)` : `${fmtDayTimeY(o.start)} to ${fmtDayTimeY(o.end)} (${dur})`}</span>
          {start > now && <span>· starts in {fmtSpan((start - now) / 1000)}</span>}
        </div>
        {reason && (
          <div className="meta reason">
            <span>{open || reason.length <= 160 ? reason : `${reason.slice(0, 160)}…`}</span>
            {reason.length > 160 && <button className="linklike small" onClick={() => setOpen(!open)}>{open ? 'less' : 'more'}</button>}
          </div>
        )}
        <div className="meta small">
          <span>Report revision {o.revision}{o.published_at ? `, published ${fmtAgo(o.published_at, now)}` : ''}</span>
          <span>· <Link to={explorerLink(o.zone, o.start, o.end)}>Chart</Link></span>
        </div>
      </div>
    </li>
  )
}

export default function Outages() {
  const now = useNow(60000)
  const [zone, setZone] = useState('BE')
  const [state, setState] = useState<OutageState>('now')
  const [kind, setKind] = useState<'' | 'forced' | 'planned'>('')
  const [fuel, setFuel] = useState('')
  const [q, setQ] = useState('')
  const [query, setQuery] = useState('')
  const r = usePoll((s) => api.outages({ zone, state, kind: kind || undefined, fuel, q: query }, s), [zone, state, kind, fuel, query], 120000)
  const d = r.data
  const z = zone.toLowerCase()
  const range = useMemo(() => ({ start: new Date(now - 30 * DAY), end: new Date(now + 60 * DAY) }), [Math.floor(now / 3600000), zone]) // eslint-disable-line react-hooks/exhaustive-deps
  const chart = usePoll((s) => api.observations([`${z}.outage.total`, `${z}.outage.forced`], range.start, range.end, 2200, s), [z, range], 600000)
  const sum = d?.summary.zones.find((x) => x.zone === zone)
  const topFuel = sum ? Object.entries(sum.by_fuel)[0] : undefined
  const counts = d?.counts[zone]
  const loading = (d?.backfill ?? []).filter((b) => !b.done)

  if (d && !d.enabled) {
    return (
      <>
        <div className="page-head"><div><h1>Outages</h1></div></div>
        <Card title="Not collected yet">
          <p>Power plant outages come from the ENTSO-E Transparency Platform and need a free API token. Add <code>ENTSOE_TOKEN</code> to <code>.env</code> and run <code>docker compose up -d</code>. The setup guide (docs/SETUP.md) explains how to get one.</p>
        </Card>
      </>
    )
  }
  return (
    <>
      <div className="page-head">
        <div>
          <h1>Outages</h1>
          <p>Power plants of 100 MW and more must report when capacity is unavailable (REMIT). These reports, from the ENTSO-E
            Transparency Platform, show planned maintenance and unplanned outages for Belgium and its neighbours, checked every
            15 minutes. Unplanned outages often explain price and imbalance moves: the inbox, event briefings and the chat use them too.</p>
        </div>
      </div>
      <div className="toolbar" role="group" aria-label="Country">
        {(d?.zones ?? Object.keys(ZONE_LABEL)).map((x) => {
          const s = d?.summary.zones.find((y) => y.zone === x)
          return (
            <span key={x} className={`chip ${zone === x ? 'on' : ''}`} role="button" tabIndex={0} aria-pressed={zone === x}
              onClick={() => { setZone(x); setFuel('') }} onKeyDown={(e) => e.key === 'Enter' && setZone(x)}>
              {ZONE_LABEL[x] ?? x}{s ? <span className="muted"> {fmtNum(s.total_mw / 1000, 1)} GW</span> : null}
            </span>
          )
        })}
      </div>
      <ErrorNote error={r.error} />
      {d && d.complete[zone] === false && (
        <div className="notice accent" role="status" style={{ marginBottom: 12 }}>Reports for {ZONE_LABEL[zone] ?? zone} are still loading in the background, so these figures are incomplete for now. They fill in over the next hour.</div>
      )}
      <div className="grid tiles">
        <div className="tile"><div className="tile-label">Unavailable now</div>
          <div className="tile-value">{sum ? fmtNum(sum.total_mw) : '–'}<span className="unit">MW</span></div>
          <div className="tile-sub">{sum ? `${sum.units} units` : 'no outage reported'}</div></div>
        <div className="tile"><div className="tile-label">Unplanned now</div>
          <div className="tile-value">{sum ? fmtNum(sum.forced_mw) : '–'}<span className="unit">MW</span></div>
          <div className="tile-sub">forced outages and derates</div></div>
        <div className="tile"><div className="tile-label">Long outages</div>
          <div className="tile-value">{sum ? fmtNum(sum.long_mw) : '–'}<span className="unit">MW</span></div>
          <div className="tile-sub">over {d?.long_days ?? 180} days: construction, mothballing, closure</div></div>
        <div className="tile"><div className="tile-label">Largest by fuel</div>
          <div className="tile-value" style={{ textTransform: 'capitalize' }}>{topFuel ? topFuel[0] : '–'}</div>
          <div className="tile-sub">{topFuel ? `${fmtNum(topFuel[1])} MW unavailable` : ''}</div></div>
      </div>
      <section className="card chart-card">
        <div className="card-head"><h2>Unavailable capacity, {ZONE_LABEL[zone] ?? zone}</h2><span className="unit">MW</span></div>
        <div className="sub">Hourly, each unit counted once. Right of “now”: planned outages as reported today; they change as plants update their reports.</div>
        <TimeChart height={220} unit="MW" digits={0} nowLine xMin={range.start.getTime() / 1000} xMax={range.end.getTime() / 1000}
          lines={[
            { id: `${z}.outage.total`, label: 'All outages', color: slotColor(1), data: chart.data?.series[`${z}.outage.total`], step: true },
            { id: `${z}.outage.forced`, label: 'Unplanned', color: slotColor(2), data: chart.data?.series[`${z}.outage.forced`], step: true },
          ]}
          emptyText={chart.loading ? 'Loading…' : 'No outage history yet: it is loading in the background'} />
      </section>
      <div className="toolbar" style={{ marginTop: 16 }}>
        <span className="seg" role="group" aria-label="When">
          {STATES.map((s) => (
            <button key={s.key} className={state === s.key ? 'on' : ''} onClick={() => setState(s.key)}>
              {s.label}{counts && s.key !== 'all' ? <span className="muted"> {counts[s.key as 'now' | 'upcoming' | 'recent']}</span> : null}
            </button>
          ))}
        </span>
        <span className="seg" role="group" aria-label="Kind">
          {([['', 'All'], ['forced', 'Unplanned'], ['planned', 'Planned']] as const).map(([k, l]) => (
            <button key={k} className={kind === k ? 'on' : ''} onClick={() => setKind(k)}>{l}</button>
          ))}
        </span>
        <select className="input" value={fuel} onChange={(e) => setFuel(e.target.value)} aria-label="Fuel" style={{ width: 'auto' }}>
          <option value="">All fuels</option>
          {(d?.fuels ?? []).map((f) => <option key={f} value={f}>{f}</option>)}
        </select>
        <form className="search" onSubmit={(e) => { e.preventDefault(); setQuery(q.trim()) }}>
          <Search aria-hidden />
          <input className="input" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Unit, plant or reason" aria-label="Search outages" />
        </form>
      </div>
      <Card title={`${d?.items.length ?? 0} ${state === 'now' ? 'units unavailable now' : state === 'upcoming' ? 'outages starting in the next 30 days' : 'outages that ended in the last 14 days'}`}
        right={d?.last_run ? <span className="small muted">checked {fmtAgo(d.last_run.started_at, now)}</span> : undefined}
        foot={<>Source: ENTSO-E Transparency Platform, unavailability of production and generation units (A80). The list shows outages of 100 MW or more, each with the largest gap its report gives; the tiles and the chart count every report, each unit once.
          {loading.length > 0 && <> History still loading: {loading.map((b) => `${ZONE_LABEL[b.key.split(':').pop() ?? ''] ?? b.key} back to ${b.oldest ? new Date(b.oldest).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' }) : '…'}`).join(', ')}.</>}</>}>
        {d && d.items.length === 0 && !r.loading && (
          <div className="empty-state">{state === 'upcoming' ? <CalendarClock /> : <CheckCircle2 />}<b>Nothing here</b>No {kind === 'forced' ? 'unplanned ' : kind === 'planned' ? 'planned ' : ''}outage of 100 MW or more {state === 'now' ? 'right now' : state === 'upcoming' ? 'starts in the next 30 days' : 'ended in the last 14 days'}{fuel ? ` for ${fuel}` : ''}{query ? ` matching “${query}”` : ''}.</div>
        )}
        <ul className="list outage-list">{(d?.items ?? []).map((o) => <OutageRow key={o.id} o={o} now={now} />)}</ul>
      </Card>
    </>
  )
}
