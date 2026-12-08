import { lazy, Suspense, useMemo, useState } from 'react'
import { Navigate, NavLink, Route, Routes } from 'react-router-dom'
import { ArrowRight, Bot, Database, Gauge, Microscope, Play, Radar, Search, ShieldCheck, Sparkles, Tags, Workflow } from 'lucide-react'
import { api, type DetectorId, type Finding } from '../api'
import { DETECTOR_LABEL, DETECTOR_ORDER, DETECTOR_TEXT, detectorIcon, FindingChartView, FindingSummary, rarityText } from '../components/Changes'
import { Badge, Card, ErrorNote } from '../components/ui'
import { fmtAgo, fmtNum, fmtSpan } from '../format'
import { useNow, usePoll } from '../hooks'

const Review = lazy(() => import('./Review'))
const Sources = lazy(() => import('./Sources'))
const LayaAdmin = lazy(() => import('./LayaAdmin'))
const AgentsAdmin = lazy(() => import('./AgentsAdmin'))
const PipelineAdmin = lazy(() => import('./PipelineAdmin'))

const ORDER: DetectorId[] = DETECTOR_ORDER

function Pipeline({ signals }: { signals?: number }) {
  const steps = [
    { icon: <Database />, title: 'Collect', text: 'Elia, Energy-Charts, regelleistung.net and news feeds, every 1 to 30 minutes.' },
    { icon: <Radar />, title: 'Detect', text: `Fifteen statistical techniques on ${signals ? `${signals} ` : ''}graphs, forecast errors, spreads and groups of graphs, every 15 minutes: shifts, steps, trends, cycles, distributions, tails, persistence, fundamentals. Each is calibrated on the graph's own last 13 months.` },
    { icon: <Sparkles />, title: 'Triage (Laya)', text: 'Per colleague, the local model Laya reads a card of the change story and decides: important? which specialists? which statistics and plots for each? In shadow mode the rarity rules still decide.' },
    { icon: <Microscope />, title: 'Investigate', text: 'The chosen specialist agents read their evidence (ACF, decomposition, change points, drivers, outages…), may ask for more, and interpret; a lead agent concludes, with every number checked.' },
  ]
  return (
    <div className="pipeline">
      {steps.map((s, i) => (
        <div key={s.title} className="pipe-step">
          <div className="pipe-head"><span className="pipe-ico">{s.icon}</span><b>{s.title}</b>{i < steps.length - 1 && <ArrowRight className="pipe-arrow" aria-hidden />}</div>
          <p>{s.text}</p>
        </div>
      ))}
    </div>
  )
}

function Calibration() {
  const c = usePoll((s) => api.calibration(s), [])
  const rows = c.data?.rows ?? []
  return (
    <Card title={<><Gauge /> Is “about 1 in N days” honest?</>}
      foot="Every day of the last 180 days is evaluated as if it were today. Promised = graphs × directions × days ÷ N. Below 1: the detector is quieter than its rarity says, because of its minimum-size rules (a 5 MW shift is not reported even if rare).">
      <ErrorNote error={c.error} />
      {c.loading && !c.data && <div className="thinking-line"><span className="spinner" /> Re-running every detector over 180 days (about 15 seconds, then cached for 6 hours)…</div>}
      {rows.length > 0 && (
        <div className="table-wrap">
          <table className="data">
            <thead><tr><th>Detector</th>{[10, 30, 90].map((n) => <th key={n} className="num" colSpan={2}>About 1 in {n} days</th>)}</tr>
              <tr><th /> {[10, 30, 90].map((n) => [<th key={`a${n}`} className="num small">fired / promised</th>, <th key={`b${n}`} className="num small">ratio</th>])}</tr></thead>
            <tbody>
              {ORDER.map((d) => (
                <tr key={d}>
                  <td>{DETECTOR_LABEL[d]}</td>
                  {[10, 30, 90].map((n) => {
                    const r = rows.find((x) => x.detector === d && x.cut === n)
                    if (!r) return [<td key={`a${n}`} />, <td key={`b${n}`} />]
                    return [
                      <td key={`a${n}`} className="num">{fmtNum(r.fired)} / {fmtNum(r.promised)}</td>,
                      <td key={`b${n}`} className="num">{r.ratio <= 1.1
                        ? <Badge kind="good" title="Fires as often as promised, or less">{r.ratio.toFixed(2)}</Badge>
                        : <Badge kind="warning" title="Fires more often than its rarity says">{r.ratio.toFixed(2)}</Badge>}</td>,
                    ]
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  )
}

function FindingRow({ f, open, onToggle }: { f: Finding; open: boolean; onToggle: () => void }) {
  return (
    <li className={`alert-item change ${open ? 'open' : ''}`}>
      <button className="row-btn" onClick={onToggle} aria-expanded={open}><FindingSummary f={f} /></button>
      {open && (
        <div className="change-body" style={{ marginLeft: 44 }}>
          {f.chart && <div className="change-chart"><FindingChartView chart={f.chart} /></div>}
          <p className="change-detail">{f.detail}</p>
          <div className="small muted mono">{f.signal} · {f.signal_kind} · direction {f.direction > 0 ? 'up' : 'down'} · history {f.history_days} days · found {fmtAgo(f.created_at)}{f.updated_at !== f.created_at ? `, updated ${fmtAgo(f.updated_at)}` : ''}</div>
        </div>
      )}
    </li>
  )
}

function Changes() {
  const now = useNow(15000)
  const [days, setDays] = useState(14)
  const [detector, setDetector] = useState<DetectorId | ''>('')
  const [minEvery, setMinEvery] = useState(30)
  const [q, setQ] = useState('')
  const [open, setOpen] = useState<number | null>(null)
  const [scan, setScan] = useState<string | null>(null)
  const [shown, setShown] = useState(25)
  const f = usePoll((s) => api.findings({ days, detector, min_every: minEvery, q }, s), [days, detector, minEvery, q], 30000)
  const d = f.data
  const total = useMemo(() => Object.values(d?.counts ?? {}).reduce((a, c) => ({ n: a.n + c.n, n30: a.n30 + c.n30, n90: a.n90 + c.n90 }), { n: 0, n30: 0, n90: 0 }), [d])
  const run = async () => {
    setScan('Running…')
    const r = await api.scanFindings()
    setScan(r.started ? 'Started: new findings appear here within a minute, then reach the inboxes.' : r.reason ?? 'Not started')
    setTimeout(() => f.refresh(), 15000)
  }
  const last = d?.last_run
  return (
    <>
      <div className="page-head">
        <div>
          <h1>Change detectors</h1>
          <p>How the app decides what to notify. Statistics find the changes and measure how rare each one is. Laya, a small local model, triages each change story per colleague and picks the specialist agents and the evidence they get; the agents interpret, and a lead agent concludes. Every alert starts from a number that can be recomputed, and every number the agents write is checked against the evidence.</p>
        </div>
      </div>
      <Pipeline />

      <div className="grid tiles" style={{ marginTop: 16 }}>
        <div className="tile"><div className="tile-label">Changes, last {days} days</div><div className="tile-value">{fmtNum(total.n)}</div><div className="tile-sub">rarer than about 1 in 7 days</div></div>
        <div className="tile"><div className="tile-label">About 1 in 30 days or rarer</div><div className="tile-value">{fmtNum(total.n30)}</div><div className="tile-sub">the “Normal” setting</div></div>
        <div className="tile"><div className="tile-label">About 1 in 90 days or rarer</div><div className="tile-value">{fmtNum(total.n90)}</div><div className="tile-sub">the “Only rare” setting</div></div>
        <div className="tile">
          <div className="tile-label">Last run</div>
          <div className="tile-value" style={{ fontSize: 18 }}>{last ? fmtAgo(last.started_at, now) : '–'}</div>
          <div className="tile-sub">
            {last?.status === 'ok' && <Badge kind="good">OK</Badge>} {last?.status === 'running' && <Badge kind="neutral">Running</Badge>} {last?.status === 'error' && <Badge kind="critical">Error</Badge>}
            {last?.finished_at ? ` ${fmtSpan((new Date(last.finished_at).getTime() - new Date(last.started_at).getTime()) / 1000)}, ${fmtNum(last.n_rows)} changed` : ''}
          </div>
        </div>
      </div>

      <div style={{ marginTop: 16 }}><Calibration /></div>

      <div className="grid side-right" style={{ marginTop: 16 }}>
        <div className="stack">
          <div className="toolbar">
            <span className={`chip ${detector === '' ? 'on' : ''}`} role="button" tabIndex={0} onClick={() => setDetector('')}>All</span>
            {ORDER.map((k) => {
              const Icon = detectorIcon(k)
              return (
                <span key={k} className={`chip ${detector === k ? 'on' : ''}`} role="button" tabIndex={0} onClick={() => setDetector(k)} title={DETECTOR_TEXT[k]}>
                  <Icon size={13} style={{ verticalAlign: -2 }} /> {DETECTOR_LABEL[k]} <span className="muted">{d?.counts[k]?.n ?? 0}</span>
                </span>
              )
            })}
          </div>
          <div className="toolbar">
            <div className="seg">{[7, 14, 30].map((n) => <button key={n} className={days === n ? 'on' : ''} onClick={() => setDays(n)}>{n} days</button>)}</div>
            <div className="seg">{[7, 30, 90].map((n) => <button key={n} className={minEvery === n ? 'on' : ''} onClick={() => setMinEvery(n)}>{rarityText(n).replace('About ', '≥ ')}</button>)}</div>
            <label className="search"><Search aria-hidden /><input className="input" placeholder="Filter by graph or words" value={q} onChange={(e) => setQ(e.target.value)} /></label>
          </div>
          <ErrorNote error={f.error} />
          <Card title={`${d?.items.length ?? 0} changes`} right={<span className="small muted">newest first; click one for its chart</span>}>
            {d && d.items.length === 0 && <div className="empty-state"><b>No changes this rare in this period</b>Lower the rarity or widen the period.</div>}
            <ul className="list">{d?.items.slice(0, shown).map((x) => <FindingRow key={x.id} f={x} open={open === x.id} onToggle={() => setOpen(open === x.id ? null : x.id)} />)}</ul>
            {d && d.items.length > shown && (
              <div style={{ textAlign: 'center', marginTop: 10 }}>
                <button className="btn" onClick={() => setShown((n) => n + 50)}>Show {Math.min(50, d.items.length - shown)} more of {d.items.length - shown}</button>
              </div>
            )}
          </Card>
        </div>
        <aside className="stack">
          <Card title="Run now" foot="The collector runs the detectors every 15 minutes and routes new changes to the inboxes every 3 minutes.">
            <button className="btn primary" onClick={run}><Play /> Run the detectors now</button>
            {scan && <p className="small muted">{scan}</p>}
          </Card>
          <Card title={`The ${ORDER.length} techniques`}>
            <ul className="det-list">
              {ORDER.map((k) => {
                const Icon = detectorIcon(k)
                return <li key={k}><Icon aria-hidden /><div><b>{DETECTOR_LABEL[k]}</b><span>{DETECTOR_TEXT[k]}</span></div></li>
              })}
            </ul>
            {d && <p className="small muted">Recent window {d.settings.recent_days} days, reference {d.settings.reference_days} days, trend {d.settings.trend_days} days, calibrated on {d.settings.history_days} days of history. Stored when rarer than about 1 in {d.settings.keep_every} days.</p>}
          </Card>
          <Card title="Why not an LLM or Laya for detection?">
            <ul className="small tight">
              <li><b>Checkable.</b> “About 1 in 45 days” can be recomputed and backtested; a model's “this looks unusual” cannot.</li>
              <li><b>Cheap and always on.</b> About 100 graphs every 15 minutes run in about 13 seconds, with no quota and no cost per check.</li>
              <li><b>No invented numbers.</b> Every figure in an alert comes from the database.</li>
              <li><b>Models where they are good.</b> Laya judges what matters to whom and routes it; the agents interpret evidence that code computed; the chat explains on request.</li>
            </ul>
          </Card>
        </aside>
      </div>
    </>
  )
}

export default function Admin() {
  const tabs = [
    { to: 'changes', icon: <Radar />, label: 'Change detectors' },
    { to: 'pipeline', icon: <Workflow />, label: 'Pipeline' },
    { to: 'laya', icon: <Sparkles />, label: 'Laya' },
    { to: 'agents', icon: <Bot />, label: 'Agents' },
    { to: 'labels', icon: <Tags />, label: 'News labels' },
    { to: 'sources', icon: <Database />, label: 'Data sources' },
  ]
  return (
    <>
      <div className="admin-bar">
        <span className="eyebrow"><ShieldCheck /> Admin</span>
        <nav className="tabs" aria-label="Admin sections">
          {tabs.map((t) => <NavLink key={t.to} to={`/admin/${t.to}`} className={({ isActive }) => `tab ${isActive ? 'on' : ''}`}>{t.icon}{t.label}</NavLink>)}
        </nav>
      </div>
      <Suspense fallback={<div className="thinking-line" style={{ padding: 40 }}><span className="spinner" /> Loading…</div>}>
        <Routes>
          <Route index element={<Navigate to="/admin/changes" replace />} />
          <Route path="changes" element={<Changes />} />
          <Route path="pipeline" element={<PipelineAdmin />} />
          <Route path="laya" element={<LayaAdmin />} />
          <Route path="agents" element={<AgentsAdmin />} />
          <Route path="labels" element={<Review />} />
          <Route path="sources" element={<Sources />} />
          <Route path="*" element={<Navigate to="/admin/changes" replace />} />
        </Routes>
      </Suspense>
    </>
  )
}
