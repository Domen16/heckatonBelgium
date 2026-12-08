/* The analysis of a change alert: Laya's decision (important? which specialists, with which evidence), and the
   investigation: the lead agent's conclusion, each specialist's interpretation, and the evidence they read (statistics
   and plots computed by code; agents cite them as [n], and every number they write is checked against them). */
import { useEffect, useMemo, useState } from 'react'
import { Bot, ChevronDown, ChevronRight, Microscope, Play, RotateCw, Sparkles, TriangleAlert } from 'lucide-react'
import { api, type AgentRun, type Alert, type ChatSource, type EvidenceItem, type Investigation, type LayaBrief } from '../api'
import { fmtAgo, fmtSpan } from '../format'
import { usePoll } from '../hooks'
import { ChartFigure } from './chat/Charts'
import { CiteContext } from './chat/Cite'
import Markdown from './chat/Markdown'
import { Badge, type StatusKind } from './ui'

const CONF: Record<string, 'good' | 'warning' | 'neutral'> = { high: 'good', medium: 'neutral', low: 'warning' }

function LayaLine({ d, names }: { d: LayaBrief; names: Record<string, string> }) {
  const by = d.source === 'laya' ? `Laya (${d.model ?? 'local model'})` : 'the rules (Laya did not answer)'
  const decides = d.mode === 'live' && d.source === 'laya'
  return (
    <div className="laya-line">
      <span className="laya-tag"><Sparkles aria-hidden /> Triage by {by}</span>
      <span>{d.important ? <Badge kind="good">Important · {d.score ?? '–'}</Badge> : <Badge kind="neutral">Not important · {d.score ?? '–'}</Badge>}</span>
      {d.reason && <span className="laya-reason">{d.reason}</span>}
      {!decides && d.source === 'laya' && d.important !== d.rules_important && (
        <span className="small muted">Shadow mode: the rarity rules decided this alert; Laya {d.important ? 'agreed it matters' : 'would not have sent it'}.</span>
      )}
      {d.agents.length > 0 && (
        <ul className="plan">
          {d.agents.map((p) => (
            <li key={p.id}><Bot aria-hidden /><b>{names[p.id] ?? p.id}</b><span className="muted"> gets {p.evidence.join(', ')}</span>
              {p.question && <div className="small">“{p.question}”</div>}</li>
          ))}
        </ul>
      )}
    </div>
  )
}

export function AgentCard({ a, defaultOpen = false }: { a: AgentRun; defaultOpen?: boolean }) {
  const [open, setOpen] = useState(defaultOpen)
  const tools = a.steps.filter((s) => !s.tool.startsWith('_'))
  return (
    <li className={`agent-card ${open ? 'open' : ''}`}>
      <button className="row-btn agent-head" onClick={() => setOpen(!open)} aria-expanded={open}>
        {open ? <ChevronDown aria-hidden /> : <ChevronRight aria-hidden />}
        <Bot aria-hidden /><b>{a.name}</b>
        <span className="muted small">{a.error ? 'failed' : `${fmtSpan(a.ms / 1000)}${tools.length ? `, ${tools.length} tool call${tools.length > 1 ? 's' : ''}` : ''}`}{a.model ? ` · ${a.model}` : ''}</span>
        {!open && a.text && <span className="agent-first">{a.text.split('\n')[0].replace(/^Finding:\s*/, '').replace(/\s*\[\d+(?:\s*[,;]\s*[\w ]+)*\]/g, '')}</span>}
      </button>
      {open && (
        <div className="agent-body">
          {a.question && <p className="small muted">Laya asked: “{a.question}”</p>}
          {a.error ? <p className="small">{a.error}</p> : <Markdown text={a.text} />}
          {tools.length > 0 && <p className="small muted">Asked for: {tools.map((s) => `${s.tool}${s.args?.product ? ` (${String(s.args.product)})` : ''}`).join(', ')}</p>}
        </div>
      )}
    </li>
  )
}

export function EvidenceList({ items }: { items: EvidenceItem[] }) {
  const [open, setOpen] = useState<string | null>(null)
  const charts = items.reduce((n, e) => n + e.charts.length, 0)
  return (
    <div className="change-sec">
      <h4>Evidence the agents read ({items.length} products, {charts} charts)</h4>
      <ul className="ev-list">
        {items.map((e) => (
          <li key={e.key} className={open === e.key ? 'open' : ''}>
            <button className="row-btn" onClick={() => setOpen(open === e.key ? null : e.key)} aria-expanded={open === e.key}>
              {open === e.key ? <ChevronDown aria-hidden /> : <ChevronRight aria-hidden />}
              <span className="cite-n">{e.cite.replace(/[[\]]/g, '')}</span><b>{e.title}</b>
              {e.requested_by !== 'laya' && <span className="small muted"> requested by {e.requested_by}</span>}
            </button>
            {open === e.key && (
              <div className="ev-body">
                <p className="small">{e.text}</p>
                {e.charts.map((c, i) => <ChartFigure key={i} c={c} />)}
              </div>
            )}
          </li>
        ))}
      </ul>
    </div>
  )
}

/** The lead agent's conclusion, and whether every number in it was found in the evidence. */
const IMPACT: Record<string, [StatusKind, string]> = {
  'already visible': ['warning', 'Already in the data'],
  expected: ['neutral', 'Expected in the data'],
  'none visible': ['good', 'Not visible in the data'],
  unclear: ['neutral', 'Impact unclear'],
}

export function ConclusionView({ inv, names }: { inv: Investigation; names: Record<string, string> }) {
  const c = inv.conclusion
  if (!c) return null
  const unverified = Object.entries(inv.checks?.unverified_numbers ?? {})
  return (
    <div className="conclusion">
      <div className="conc-head"><b>{c.headline}</b> <Badge kind={CONF[c.confidence] ?? 'neutral'}>Confidence {c.confidence}</Badge>
        {c.impact && <Badge kind={IMPACT[c.impact]?.[0] ?? 'neutral'} title="Whether the news shows in the data">{IMPACT[c.impact]?.[1] ?? c.impact}</Badge>}</div>
      {c.impact_detail && <p className="small"><b>In the data: </b>{c.impact_detail}</p>}
      <Markdown text={c.what_happened} />
      {c.causes.length > 0 && (
        <ol className="causes">
          {c.causes.map((x, i) => (
            <li key={i}><span className={`conf ${x.confidence}`}>{x.confidence}</span><div><b>{x.cause}</b><Markdown text={x.support} /></div></li>
          ))}
        </ol>
      )}
      {c.not_explained && !/^nothing\.?$/i.test(c.not_explained) && <p className="small"><b>Not explained: </b>{c.not_explained}</p>}
      {c.disagreements && !/^none\.?$/i.test(c.disagreements) && <p className="small"><b>Where the specialists disagree: </b>{c.disagreements}</p>}
      {c.watch_next.length > 0 && <p className="small"><b>Watch next: </b>{c.watch_next.join(' · ')}</p>}
      {unverified.length > 0
        ? <p className="small warn-line"><TriangleAlert aria-hidden /> Numbers not found in the evidence: {unverified.map(([k, v]) => `${names[k] ?? k}: ${v.join(', ')}`).join('; ')}</p>
        : <p className="small muted">Every number above appears in the evidence or a database result. Lead agent: {inv.model}{inv.finished_at ? `, ${fmtAgo(inv.finished_at)}` : ''}.</p>}
    </div>
  )
}

export default function Analysis({ profileId, alert }: { profileId: string; alert: Alert }) {
  const [startedId, setStartedId] = useState<number | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const [polling, setPolling] = useState(alert.investigation?.status === 'queued' || alert.investigation?.status === 'running')
  const r = usePoll((s) => api.investigation(profileId, alert.id, s), [profileId, alert.id], polling ? 4000 : undefined)
  const inv = r.data?.investigation ?? null
  const dec = r.data?.decision ?? alert.decision ?? null
  const names = r.data?.agents ?? {}
  const waiting = startedId !== null && inv?.id !== startedId   // the new run has not shown up yet
  const busy = waiting || inv?.status === 'queued' || inv?.status === 'running'
  useEffect(() => {
    setPolling(busy)
    if (!busy) setStartedId(null)
  }, [busy])
  const sources = useMemo(() => new Map<number, ChatSource>((inv?.sources ?? []).map((s) => [s.n, s])), [inv?.sources])
  const go = async () => {
    setErr(null)
    try {
      const res = await api.investigate(profileId, alert.id)
      setStartedId(res.id)
      setPolling(true)
      r.refresh()
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    }
  }
  const c = inv?.status === 'done' ? inv.conclusion : null
  return (
    <CiteContext.Provider value={{ sources, flash: () => undefined }}>
      <div className="change-sec analysis">
        <h4><Microscope aria-hidden /> Analysis by the specialist agents</h4>
        {dec && <LayaLine d={dec} names={names} />}
        {busy && (
          <div className="thinking-line"><span className="spinner" />
            {(inv?.plan ?? dec?.agents ?? []).map((p) => names[p.id] ?? p.id).join(', ') || 'The agents'} {inv?.status === 'queued' ? 'are queued' : 'are reading the evidence'}… (about a minute)
          </div>
        )}
        {c && inv && <ConclusionView inv={inv} names={names} />}
        {inv?.status === 'failed' && <p className="small warn-line"><TriangleAlert aria-hidden /> The investigation failed: {inv.error}</p>}
        {inv?.agents && inv.agents.length > 0 && !busy && (
          <ul className="agent-list">{inv.agents.map((a) => <AgentCard key={a.id} a={a} />)}</ul>
        )}
        {inv?.evidence && inv.evidence.length > 0 && !busy && <EvidenceList items={inv.evidence} />}
        <div className="change-actions">
          {!busy && (
            <button className={`btn tiny ${inv ? '' : 'primary'}`} onClick={go}>
              {inv ? <><RotateCw /> Investigate again</> : <><Play /> Investigate with the agents</>}
            </button>
          )}
          {!inv && !busy && <span className="small muted">Laya's chosen specialists read the statistics and plots, then a lead agent concludes.</span>}
          {err && <span className="small warn-line">{err}</span>}
        </div>
      </div>
    </CiteContext.Provider>
  )
}
