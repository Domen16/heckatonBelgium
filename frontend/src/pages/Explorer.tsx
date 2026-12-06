import { useMemo, useRef, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { api, csvUrl, type SeriesMeta } from '../api'
import TimeChart, { type ChartLine } from '../components/TimeChart'
import { Card, ErrorNote } from '../components/ui'
import { digitsFor, fmtBucket, fmtDate, fmtDayTime, fmtFull, fmtNum } from '../format'
import { usePoll } from '../hooks'
import { slotColor, useThemeVersion } from '../theme'

const PRESETS: { key: string; label: string; hours: number }[] = [
  { key: '24h', label: '24 h', hours: 24 },
  { key: '7d', label: '7 d', hours: 24 * 7 },
  { key: '30d', label: '30 d', hours: 24 * 30 },
  { key: '90d', label: '90 d', hours: 24 * 90 },
  { key: '1y', label: '1 y', hours: 24 * 365 },
  { key: 'all', label: 'All', hours: 0 },
]
const MAX_SELECTED = 24
const STEP_UNITS = ['€/MWh', '€/MW']

function toLocalInput(d: Date): string {
  const p = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}`
}

export default function Explorer() {
  const [params, setParams] = useSearchParams()
  const ids = useMemo(() => (params.get('ids') ?? 'be.imbalance.price,be.price.da').split(',').filter(Boolean), [params])
  const range = params.get('range') ?? (params.get('from') ? 'custom' : '7d')
  const [filter, setFilter] = useState('')
  const [showTable, setShowTable] = useState(false)
  const theme = useThemeVersion()

  const catalog = usePoll((s) => api.series(s), [], 120000)
  const byId = useMemo(() => new Map((catalog.data?.series ?? []).map((s) => [s.id, s])), [catalog.data])

  // time window
  const [start, end] = useMemo(() => {
    const now = Date.now()
    if (range === 'custom') {
      const f = params.get('from')
      const t = params.get('to')
      return [f ? new Date(f) : new Date(now - 7 * 86400e3), t ? new Date(t) : new Date(now)]
    }
    if (range === 'all') {
      const sel = ids.map((i) => byId.get(i)).filter(Boolean) as SeriesMeta[]
      const firsts = sel.map((s) => s.first_ts).filter(Boolean).map((x) => new Date(x!).getTime())
      const lasts = sel.map((s) => s.last_ts).filter(Boolean).map((x) => new Date(x!).getTime())
      return [new Date(firsts.length ? Math.min(...firsts) : now - 365 * 86400e3), new Date(lasts.length ? Math.max(...lasts) + 900e3 : now)]
    }
    const p = PRESETS.find((x) => x.key === range) ?? PRESETS[1]
    return [new Date(now - p.hours * 3600e3), new Date(now + (p.hours <= 24 ? 12 : 36) * 3600e3)]
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [range, params, ids.join(','), range === 'all' ? byId : null])

  const obs = usePoll(
    (s) => (ids.length ? api.observations(ids, start, end, 3000, s) : Promise.resolve(undefined)),
    [ids.join(','), start.getTime(), end.getTime()],
  )

  // Colour follows the series: a series keeps its slot while selected; a removed series frees its slot.
  const slots = useRef(new Map<string, number>())
  const groups = useMemo(() => {
    const m = slots.current
    for (const k of [...m.keys()]) if (!ids.includes(k)) m.delete(k)
    const byUnit = new Map<string, string[]>()
    for (const id of ids) {
      const unit = byId.get(id)?.unit ?? '?'
      byUnit.set(unit, [...(byUnit.get(unit) ?? []), id])
    }
    const out: { unit: string; ids: string[] }[] = []
    for (const [unit, list] of byUnit) {
      for (let i = 0; i < list.length; i += 8) {
        const chunk = list.slice(i, i + 8)
        const used = new Set(chunk.map((id) => m.get(id)).filter((x): x is number => x !== undefined))
        for (const id of chunk) {
          if (m.has(id)) continue
          let s = 1
          while (used.has(s) && s < 8) s++
          m.set(id, s)
          used.add(s)
        }
        out.push({ unit, ids: chunk })
      }
    }
    return out
  }, [ids, byId])

  const setIds = (next: string[]) => {
    const p = new URLSearchParams(params)
    p.set('ids', next.join(','))
    setParams(p, { replace: true })
  }
  const toggle = (id: string) => {
    if (ids.includes(id)) setIds(ids.filter((x) => x !== id))
    else if (ids.length < MAX_SELECTED) setIds([...ids, id])
  }
  const setRange = (key: string) => {
    const p = new URLSearchParams(params)
    p.set('range', key)
    if (key === 'custom') {
      p.set('from', start.toISOString())
      p.set('to', end.toISOString())
    } else {
      p.delete('from')
      p.delete('to')
    }
    setParams(p, { replace: true })
  }
  const setCustom = (which: 'from' | 'to', value: string) => {
    if (!value) return
    const p = new URLSearchParams(params)
    p.set('range', 'custom')
    p.set('from', which === 'from' ? new Date(value).toISOString() : start.toISOString())
    p.set('to', which === 'to' ? new Date(value).toISOString() : end.toISOString())
    setParams(p, { replace: true })
  }

  const q = filter.trim().toLowerCase()
  const cats = catalog.data?.categories ?? []
  const series = catalog.data?.series ?? []
  const bucket = obs.data?.bucket_seconds
  const anyAggregated = obs.data && Object.values(obs.data.series).some((s) => s.aggregated)

  const tableRows = useMemo(() => {
    if (!showTable || !obs.data) return []
    const rows = new Map<number, Record<string, number>>()
    for (const id of ids) {
      const s = obs.data.series[id]
      if (!s) continue
      s.t.forEach((t, i) => {
        const r = rows.get(t) ?? {}
        r[id] = s.v[i]
        rows.set(t, r)
      })
    }
    return [...rows.entries()].sort((a, b) => b[0] - a[0]).slice(0, 3000)
  }, [showTable, obs.data, ids])

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Explorer</h1>
          <p>Pick any series and time range. Series with the same unit share a chart; different units get separate charts. Drag across a chart to zoom, double-click to reset. The URL keeps your selection, so you can share it.</p>
        </div>
      </div>
      <div className="grid side">
        <aside className="card picker">
          <input className="input" style={{ width: '100%', marginBottom: 8 }} placeholder="Search series…" value={filter} onChange={(e) => setFilter(e.target.value)} />
          <div className="row small muted" style={{ justifyContent: 'space-between', marginBottom: 4 }}>
            <span>{ids.length} selected</span>
            {ids.length > 0 && <button className="btn" style={{ padding: '2px 8px' }} onClick={() => setIds([])}>Clear</button>}
          </div>
          <ErrorNote error={catalog.error} />
          {cats.map((cat) => {
            const items = series.filter((s) => s.category === cat && (!q || s.name.toLowerCase().includes(q) || s.id.includes(q)))
            if (!items.length) return null
            const nSel = items.filter((s) => ids.includes(s.id)).length
            return (
              <details key={cat} open={!!q || nSel > 0 || ['Imbalance', 'Prices'].includes(cat)}>
                <summary>{cat} <span className="n">{nSel ? `${nSel}/` : ''}{items.length}</span></summary>
                {items.map((s) => {
                  const on = ids.includes(s.id)
                  const slot = slots.current.get(s.id)
                  return (
                    <label key={s.id} className={s.n ? '' : 'empty'}>
                      <input type="checkbox" checked={on} onChange={() => toggle(s.id)} disabled={!on && ids.length >= MAX_SELECTED} />
                      <span style={{ flex: 1 }}>
                        {s.name}
                        <span className="meta">{s.unit} · {s.n ? `${fmtNum(s.n)} pts since ${fmtDate(s.first_ts)}` : 'no data yet'}</span>
                      </span>
                      {on && slot && <span className="slot-dot" style={{ background: slotColor(slot) }} />}
                    </label>
                  )
                })}
              </details>
            )
          })}
        </aside>

        <div className="stack">
          <div className="toolbar">
            <div className="seg" role="group" aria-label="Time range">
              {PRESETS.map((p) => (
                <button key={p.key} className={range === p.key ? 'on' : ''} onClick={() => setRange(p.key)}>{p.label}</button>
              ))}
              <button className={range === 'custom' ? 'on' : ''} onClick={() => setRange('custom')}>Custom</button>
            </div>
            {range === 'custom' && (
              <>
                <input type="datetime-local" className="input" value={toLocalInput(start)} onChange={(e) => setCustom('from', e.target.value)} />
                <span className="muted">to</span>
                <input type="datetime-local" className="input" value={toLocalInput(end)} onChange={(e) => setCustom('to', e.target.value)} />
              </>
            )}
            <span style={{ flex: 1 }} />
            <button className="btn" onClick={() => setShowTable((v) => !v)}>{showTable ? 'Show charts' : 'Show table'}</button>
            {ids.length > 0 && <a className="btn" href={csvUrl(ids, start, end)}>Download CSV (raw)</a>}
          </div>
          <div className="small muted">
            {fmtFull(start)} → {fmtFull(end)}
            {bucket && anyAggregated ? ` · showing ${fmtBucket(bucket)} averages with the min–max range shaded; zoom in or download the CSV for raw values` : ''}
            {obs.loading && ' · loading…'}
          </div>
          <ErrorNote error={obs.error} />
          {ids.length === 0 && <div className="notice">Select one or more series on the left.</div>}

          {!showTable && groups.map((g, gi) => {
            const lines: ChartLine[] = g.ids.map((id) => ({
              id,
              label: byId.get(id)?.name ?? id,
              color: slotColor(slots.current.get(id) ?? 1),
              data: obs.data?.series[id],
              step: STEP_UNITS.includes(g.unit),
            }))
            return (
              <Card key={`${g.unit}-${gi}-${theme}`} title={g.ids.length === 1 ? (byId.get(g.ids[0])?.name ?? g.ids[0]) : `${g.ids.length} series`} unit={g.unit}>
                <TimeChart lines={lines} unit={g.unit} digits={digitsFor(g.unit)} height={320} zeroLine nowLine xMin={start.getTime() / 1000} xMax={end.getTime() / 1000} />
              </Card>
            )
          })}

          {showTable && obs.data && (
            <Card title="Table" foot={tableRows.length >= 3000 ? 'First 3,000 rows (newest first). Download the CSV for everything.' : undefined}>
              <div className="table-wrap" style={{ maxHeight: 600 }}>
                <table className="data">
                  <thead>
                    <tr>
                      <th>Time (Brussels)</th>
                      {ids.map((id) => <th key={id} className="num">{byId.get(id)?.name ?? id}<br /><span className="muted">{byId.get(id)?.unit}</span></th>)}
                    </tr>
                  </thead>
                  <tbody>
                    {tableRows.map(([t, r]) => (
                      <tr key={t}>
                        <td className="nowrap">{fmtDayTime(t)}</td>
                        {ids.map((id) => <td key={id} className="num">{r[id] === undefined ? '' : fmtNum(r[id], digitsFor(byId.get(id)?.unit))}</td>)}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Card>
          )}

          {ids.length > 0 && <MovesWith ids={ids.slice(0, 3)} selected={ids} add={(id) => setIds([...ids, id])} />}

          {ids.length > 0 && (
            <Card title="About the selected series">
              <div className="table-wrap">
                <table className="data">
                  <thead><tr><th>Series</th><th>Source</th><th>Licence</th><th>Resolution</th><th className="num">Points</th><th>Coverage</th></tr></thead>
                  <tbody>
                    {ids.map((id) => {
                      const s = byId.get(id)
                      return (
                        <tr key={id}>
                          <td>
                            <div>{s?.name ?? id}</div>
                            <div className="mono muted">{id}</div>
                            {s?.description && <div className="small muted" style={{ maxWidth: 380 }}>{s.description}</div>}
                          </td>
                          <td className="small">{s?.source_url ? <a href={s.source_url} target="_blank" rel="noreferrer">{s.source}</a> : s?.source}</td>
                          <td className="small">{s?.license}</td>
                          <td className="small nowrap">{s?.resolution}</td>
                          <td className="num">{fmtNum(s?.n ?? null)}</td>
                          <td className="small nowrap">{fmtDate(s?.first_ts)} → {fmtDayTime(s?.last_ts)}</td>
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
              </div>
            </Card>
          )}
        </div>
      </div>
    </>
  )
}

/** Graphs that move together with the selected ones (correlation of hourly changes, daily pattern removed). */
function MovesWith({ ids, selected, add }: { ids: string[]; selected: string[]; add: (id: string) => void }) {
  const links = usePoll((sig) => Promise.all(ids.map((id) => api.seriesLinks(id, sig))), [ids.join(',')])
  const rows = (links.data ?? []).filter((r) => r.links.length > 0)
  return (
    <Card title="Moves with" foot="Correlation of hourly changes over the last 90 days, after removing each graph's usual daily pattern; lags up to 3 hours. Graphs that move together may share a cause: this is not proof that one drives the other.">
      {links.loading && !links.data && <div className="small muted">Loading…</div>}
      {links.data && rows.length === 0 && <div className="small muted">No graph moves clearly with the selected ones.</div>}
      {rows.map((r) => (
        <div key={r.series} style={{ marginBottom: 8 }}>
          <div className="small" style={{ fontWeight: 600 }}>{r.series}</div>
          <ul className="plain small">
            {r.links.slice(0, 6).map((l) => (
              <li key={l.series}>
                {selected.includes(l.series) ? <span className="tag muted">shown</span> : <button className="btn tiny" onClick={() => add(l.series)}>Add</button>}{' '}
                {l.name} <span className="muted">— {l.text}</span>
              </li>
            ))}
          </ul>
        </div>
      ))}
    </Card>
  )
}
