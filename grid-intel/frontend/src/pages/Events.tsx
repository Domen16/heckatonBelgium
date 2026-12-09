import { useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api } from '../api'
import { Card, ErrorNote, SeverityBadge } from '../components/ui'
import { digitsFor, fmtDayTime, fmtNum, fmtSpan, fmtWhen } from '../format'
import { usePoll } from '../hooks'

const SEVERITIES = ['critical', 'serious', 'warning'] as const
const PAGE = 100

export default function Events() {
  const [rule, setRule] = useState('')
  const [severity, setSeverity] = useState<string[]>([])
  const [limit, setLimit] = useState(PAGE)
  const navigate = useNavigate()
  const ev = usePoll(
    (s) => api.events({ limit, rule: rule || undefined, severity: severity.join(',') || undefined }, s),
    [rule, severity.join(','), limit],
    60000,
  )

  const countsByRule = useMemo(() => {
    const m = new Map<string, number>()
    for (const c of ev.data?.counts ?? []) m.set(c.rule, (m.get(c.rule) ?? 0) + c.n)
    return m
  }, [ev.data])

  const toggleSev = (s: string) => setSeverity((cur) => (cur.includes(s) ? cur.filter((x) => x !== s) : [...cur, s]))

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Anomaly events</h1>
          <p>
            Each event is a run of consecutive intervals where a rule fired, with its start, end and peak. Rules are plain thresholds
            on public data (no AI yet), re-checked every 5 minutes for recent data and hourly for all history. Live data is
            provisional: an event can change or disappear when Elia revises the values.
          </p>
        </div>
      </div>
      <ErrorNote error={ev.error} />

      <Card title="Rules">
        <div className="table-wrap">
          <table className="data">
            <thead><tr><th>Rule</th><th>Series</th><th className="num">Threshold</th><th className="num">Events</th><th /></tr></thead>
            <tbody>
              {ev.data?.rules.map((r) => (
                <tr key={r.id} className="clickable" onClick={() => setRule(rule === r.id ? '' : r.id)}>
                  <td>{r.label}<div className="mono muted">{r.id}</div></td>
                  <td className="mono small">{r.series_id}{r.compare_to ? ` − ${r.compare_to}` : ''}</td>
                  <td className="num">{r.unit === 'MW' || r.unit === '€/MWh' ? `${r.id.includes('negative') ? '< ' : '≥ '}${fmtNum(r.threshold)} ${r.unit}` : `≥ ${r.threshold} ${r.unit}`}</td>
                  <td className="num">{fmtNum(countsByRule.get(r.id) ?? 0)}</td>
                  <td className="small">{rule === r.id ? <strong>filtering ✓</strong> : <span className="muted">filter</span>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>

      <div className="toolbar" style={{ marginTop: 16 }}>
        {SEVERITIES.map((s) => (
          <span key={s} className={`chip ${severity.includes(s) ? 'on' : ''}`} onClick={() => toggleSev(s)} role="button" tabIndex={0}>
            {s[0].toUpperCase() + s.slice(1)}
          </span>
        ))}
        {rule && <span className="chip on" onClick={() => setRule('')} role="button" tabIndex={0}>{rule} ✕</span>}
        <span className="muted small">{ev.data ? `${fmtNum(ev.data.total)} events` : ''}</span>
      </div>

      <section className="card">
        <div className="table-wrap">
          <table className="data">
            <thead>
              <tr><th>Severity</th><th>Event</th><th>Start (Brussels)</th><th>Duration</th><th className="num">Peak</th><th>Series</th></tr>
            </thead>
            <tbody>
              {ev.data?.events.map((e) => {
                const dur = (new Date(e.ts_end).getTime() - new Date(e.ts_start).getTime()) / 1000
                return (
                  <tr key={e.id} className="clickable" onClick={() => navigate(`/events/${e.id}`)}>
                    <td><SeverityBadge severity={e.severity} /></td>
                    <td>{e.title}</td>
                    <td className="nowrap">{fmtDayTime(e.ts_start)}</td>
                    <td className="nowrap">{fmtSpan(dur + 900)}{dur > 0 ? ` (to ${fmtWhen(e.ts_end)})` : ''}</td>
                    <td className="num">{e.rule.endsWith('_jump') ? `${fmtNum(e.peak_value, 1)}×` : fmtNum(e.peak_value, digitsFor(e.series_unit))}</td>
                    <td className="small">{e.series_name ?? e.series_id}</td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
        {ev.data && ev.data.events.length === 0 && <div className="muted small">No events match. While the backfill runs, events appear as history arrives.</div>}
        {ev.data && ev.data.total > ev.data.events.length && (
          <div style={{ marginTop: 12 }}><button className="btn" onClick={() => setLimit((l) => l + PAGE)}>Show more</button></div>
        )}
      </section>
    </>
  )
}
