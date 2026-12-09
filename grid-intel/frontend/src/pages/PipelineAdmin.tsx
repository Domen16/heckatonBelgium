/* Admin -> Pipeline: every story end to end (and, under News, every news item: ./NewsPipeline.tsx). What the detectors found (the trigger), the card sent to Laya, what Laya
   said (next to the rules and the labels), the specialist agents it called and what each one wrote, and the lead
   agent's full response with its evidence. "Ask Laya again" runs a stored story through the current Laya and its
   agents as a new trace; nothing from this page reaches an inbox. */
import { useEffect, useMemo, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { Bot, FileText, Microscope, Newspaper, Play, Radar, RotateCw, Sparkles, TriangleAlert } from 'lucide-react'
import { api, type ChatSource, type PipelineRow, type PipelineShow, type PipelineTrace } from '../api'
import { AgentCard, ConclusionView, EvidenceList } from '../components/Analysis'
import { DETECTOR_LABEL, FindingChartView, rarityText } from '../components/Changes'
import { CiteContext } from '../components/chat/Cite'
import { LayaProbs, parseRaw } from '../components/LayaProbs'
import { Step } from '../components/TraceStep'
import { Badge, ErrorNote } from '../components/ui'
import { fmtAgo, fmtDayTime, fmtSpan } from '../format'
import { usePoll } from '../hooks'
import NewsPipeline from './NewsPipeline'

const SHOW: { id: PipelineShow; label: string }[] = [
  { id: 'all', label: 'All' },
  { id: 'laya', label: 'Decided by Laya' },
  { id: 'important', label: 'Said important' },
  { id: 'investigated', label: 'With agents' },
]
const MODE: Record<string, string> = {
  shadow: 'Shadow mode: the rules decided who was told; Laya\'s answer was stored next to them.',
  live: 'Live mode: Laya decided who was told.',
  offline: 'Built for labelling; not sent to anyone.',
  rerun: 'Asked again by hand from this page; not sent to anyone.',
  rules: 'Rules only: Laya was not asked.',
}
const pct = (v: number | null | undefined) => (v === null || v === undefined ? '–' : `${Math.round(v * 100)}%`)
const yesNo = (v: boolean | null | undefined) => v === null || v === undefined ? <span className="muted">–</span>
  : v ? <Badge kind="good">Send</Badge> : <Badge kind="neutral">Leave out</Badge>

function Trace({ id, names, onOpen }: { id: number; names: Record<string, string>; onOpen: (id: number) => void }) {
  const [polling, setPolling] = useState(false)
  const t = usePoll((s) => api.pipelineTrace(id, s), [id], polling ? 4000 : undefined)
  const [busyMsg, setBusyMsg] = useState<string | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const d: PipelineTrace | null = t.data ?? null
  const inv = d?.investigations[0] ?? null
  const running = !!d?.investigations.some((i) => i.status === 'queued' || i.status === 'running')
  useEffect(() => { setPolling(running) }, [running])
  const sources = useMemo(() => new Map<number, ChatSource>((inv?.sources ?? []).map((s) => [s.n, s])), [inv?.sources])

  const rerun = async () => {
    setErr(null); setBusyMsg('Asking Laya on the same card (10–25 s)…')
    try {
      const r = await api.pipelineRerun(id)
      onOpen(r.id)
    } catch (e) { setErr(e instanceof Error ? e.message : String(e)) } finally { setBusyMsg(null) }
  }
  const investigate = async () => {
    setErr(null)
    try { await api.pipelineInvestigate(id); setPolling(true); t.refresh() } catch (e) { setErr(e instanceof Error ? e.message : String(e)) }
  }

  if (!d) return <div className="trace"><ErrorNote error={t.error} />{!t.error && <div className="thinking-line"><span className="spinner" /> Loading the trace…</div>}</div>
  const dec = d.decision
  const lead = d.story.find((f) => f.id === dec.finding_id) ?? d.story[0]
  const rest = d.story.filter((f) => f !== lead)
  const raw = parseRaw(dec.raw)
  const why = d.alert?.why ?? dec.card.match(/^Why it reached them: (.*)$/m)?.[1] ?? null
  const claude = d.labels.find((l) => l.labeler === 'claude')
  const human = d.labels.find((l) => l.labeler === 'human')
  const plan = inv?.plan ?? dec.agents
  const fullResponse = inv ? {
    status: inv.status, provider: inv.provider, model: inv.model, plan: inv.plan, conclusion: inv.conclusion, checks: inv.checks,
    agents: (inv.agents ?? []).map((a) => ({ id: a.id, name: a.name, question: a.question, evidence: a.evidence, model: a.model, ms: a.ms, error: a.error, text: a.text })),
    evidence: (inv.evidence ?? []).map((e) => ({ cite: e.cite, title: e.title, requested_by: e.requested_by, text: e.text })),
  } : null

  return (
    <CiteContext.Provider value={{ sources, flash: () => undefined }}>
      <div className="trace">
        <div className="toolbar trace-actions">
          <button className="btn tiny primary" onClick={rerun} disabled={!!busyMsg || running}><RotateCw /> Ask Laya again and run its agents</button>
          {!running && <button className="btn tiny" onClick={investigate} disabled={!!busyMsg}><Play /> {inv ? 'Run the agents again' : 'Run the agents on this plan'}</button>}
          <span className="small muted">Results show up here as a new trace; nothing reaches an inbox.</span>
          {busyMsg && <span className="small"><span className="spinner" /> {busyMsg}</span>}
          {err && <span className="small warn-line">{err}</span>}
        </div>

        <Step n={1} icon={<Radar />} title="What triggered" sub={`${d.story.length} change${d.story.length === 1 ? '' : 's'} on overlapping days`}>
          {lead && (
            <div className="trace-lead">
              <div><b>{lead.title}</b></div>
              <div className="small muted">
                {DETECTOR_LABEL[lead.detector] ?? lead.detector} · {rarityText(lead.every_days, lead.beyond, lead.history_days)} · {lead.series_name ?? lead.series_id}{lead.category ? ` (${lead.category})` : ''}
              </div>
              <p className="small">{lead.detail}</p>
              {lead.chart && <FindingChartView chart={lead.chart} height={170} />}
            </div>
          )}
          {rest.length > 0 && (
            <ul className="small tight trace-others">
              {rest.map((f) => <li key={f.id}>{f.title} <span className="muted">· {DETECTOR_LABEL[f.detector] ?? f.detector} · {rarityText(f.every_days, f.beyond, f.history_days)}</span></li>)}
            </ul>
          )}
          {why && <p className="small"><b>Why it reached {d.profile?.label ?? 'them'}: </b>{why}</p>}
        </Step>

        <Step n={2} icon={<FileText />} title="Sent to Laya" sub={`${fmtDayTime(dec.created_at)} · ${fmtAgo(dec.created_at)}`}>
          <p className="small">For <b>{d.profile?.label ?? 'no profile'}</b>{d.profile?.description ? <span className="muted">: {d.profile.description}</span> : null}</p>
          <p className="small muted">{MODE[dec.mode] ?? dec.mode}{d.alert ? ` An alert went to the inbox (${fmtAgo(d.alert.created_at)}).` : ' No alert went to the inbox.'}</p>
          <details><summary className="small">The card Laya read ({dec.card.length.toLocaleString()} characters)</summary><pre className="card-text">{dec.card}</pre></details>
        </Step>

        <Step n={3} icon={<Sparkles />} title="What Laya said"
          sub={dec.source === 'laya' ? `${dec.model ?? 'Laya'}${dec.latency_ms ? ` · ${fmtSpan(dec.latency_ms / 1000)}` : ''}` : 'Laya did not answer'}>
          {dec.source === 'laya'
            ? <div className="laya-line"><span>{dec.important ? <Badge kind="good">Send · {dec.score ?? '–'}</Badge> : <Badge kind="neutral">Leave out · {dec.score ?? '–'}</Badge>}</span>
                {dec.reason && <span className="laya-reason">{dec.reason}</span>}</div>
            : <p className="small">{dec.mode === 'offline' ? 'This card was built for labelling, so Laya was not asked; the rules\' answer is below.' : `The rules decided${dec.error ? ` (Laya: ${dec.error})` : ''}.`}</p>}
          {raw && <LayaProbs r={raw} agentP={d.agent_p} names={names} />}
          <div className="table-wrap" style={{ marginTop: 8 }}>
            <table className="data small">
              <thead><tr><th /><th>Answer</th><th>Specialists</th><th>Why</th></tr></thead>
              <tbody>
                {dec.source === 'laya' && <tr><td>Laya</td><td>{yesNo(dec.important)}</td><td>{dec.agents.map((a) => names[a.id] ?? a.id).join(', ') || '–'}</td><td>{dec.reason}</td></tr>}
                <tr><td>Rules</td><td>{yesNo(dec.rules_important)}</td><td>{dec.source === 'rules' ? dec.agents.map((a) => names[a.id] ?? a.id).join(', ') || '–' : <span className="muted">by graph category</span>}</td><td className="muted">rarity against the colleague's setting</td></tr>
                {claude && <tr><td>Claude's label</td><td>{yesNo(claude.important)}</td><td>{(claude.agents ?? []).map((a) => names[a.id] ?? a.id).join(', ') || '–'}</td><td>{claude.reason}</td></tr>}
                {human && <tr><td>Colleague's label</td><td>{yesNo(human.important)}</td><td>{(human.agents ?? []).map((a) => names[a.id] ?? a.id).join(', ') || '–'}</td><td>{human.reason}</td></tr>}
              </tbody>
            </table>
          </div>
          {dec.raw && <details style={{ marginTop: 6 }}><summary className="small">Laya's raw answer</summary><pre className="card-text">{dec.raw}</pre></details>}
        </Step>

        <Step n={4} icon={<Bot />} title="Agents called"
          sub={inv ? `${inv.trigger === 'auto' ? 'started on their own' : 'started by hand'}${inv.provider ? ` · ${inv.provider}` : ''} · ${inv.status}` : 'none yet'}>
          {plan.length > 0 && (
            <ul className="plan">
              {plan.map((p) => (
                <li key={p.id}><Bot aria-hidden /><b>{names[p.id] ?? p.id}</b><span className="muted"> gets {p.evidence.join(', ') || 'the graph'}</span>
                  {p.question && <div className="small">“{p.question}”</div>}</li>
              ))}
            </ul>
          )}
          {!inv && <p className="small muted">{dec.important ? 'No investigation ran for this decision.' : 'Not sent, so no agents ran.'} "Run the agents on this plan" starts them anyway.</p>}
          {running && <div className="thinking-line"><span className="spinner" /> {plan.map((p) => names[p.id] ?? p.id).join(', ')} {inv?.status === 'queued' ? 'are queued' : 'are reading the evidence'}… (about a minute)</div>}
          {inv?.status === 'failed' && <p className="small warn-line"><TriangleAlert aria-hidden /> The investigation failed: {inv.error}</p>}
          {inv?.agents && inv.agents.length > 0 && !running && <ul className="agent-list">{inv.agents.map((a) => <AgentCard key={a.id} a={a} defaultOpen />)}</ul>}
        </Step>

        <Step n={5} icon={<Microscope />} title="Full response" sub={inv?.finished_at ? `${inv.model ?? ''} · ${fmtAgo(inv.finished_at)}` : undefined}>
          {inv?.status === 'done' && inv.conclusion ? <ConclusionView inv={inv} names={names} /> : <p className="small muted">{running ? 'Waiting for the agents.' : 'No response yet.'}</p>}
          {inv?.evidence && inv.evidence.length > 0 && !running && <EvidenceList items={inv.evidence} />}
          {fullResponse && <details><summary className="small">The full response as JSON</summary><pre className="card-text">{JSON.stringify(fullResponse, null, 2)}</pre></details>}
          {d.investigations.length > 1 && (
            <p className="small muted">Earlier runs of the agents on this decision: {d.investigations.slice(1).map((i) => `${i.status}${i.conclusion?.headline ? ` (“${i.conclusion.headline}”)` : ''}, ${fmtAgo(i.created_at)}`).join('; ')}</p>
          )}
        </Step>

        {d.others.length > 0 && (
          <p className="small muted trace-more">Other traces of this story for this colleague:{' '}
            {d.others.map((o, i) => (
              <span key={o.id}>{i > 0 && ', '}<button className="link-btn" onClick={() => onOpen(o.id)}>
                {o.source === 'laya' ? `Laya (${o.model ?? '?'})` : 'rules'} {o.important ? 'send' : 'leave out'}, {fmtAgo(o.created_at)}</button></span>
            ))}
          </p>
        )}
      </div>
    </CiteContext.Provider>
  )
}

function Row({ r, open, names, onToggle, onOpen }: { r: PipelineRow; open: boolean; names: Record<string, string>; onToggle: () => void; onOpen: (id: number) => void }) {
  const agents = (r.inv_plan ?? r.agents).map((a) => names[a.id] ?? a.id)
  return (
    <li className={`alert-item trace-item ${open ? 'open' : ''}`}>
      <button className="row-btn" onClick={onToggle} aria-expanded={open}>
        <span className="ico">{r.inv_id ? <Microscope /> : r.source === 'laya' ? <Sparkles /> : <Radar />}</span>
        <div className="body">
          <div className="title">{r.title ?? `Finding ${r.finding_id}`}</div>
          <div className="meta">
            <span>{fmtAgo(r.created_at)}</span>
            <span>· {r.profile_label ?? 'no profile'}</span>
            {r.detector && <span>· {DETECTOR_LABEL[r.detector] ?? r.detector}</span>}
            {r.every_days !== null && <span>· {rarityText(r.every_days, r.beyond, r.history_days)}</span>}
            <span>· rules: {r.rules_important ? 'send' : 'leave out'}</span>
            <span>· {r.source === 'laya'
              ? <>Laya{r.model && !r.model.startsWith('laya') ? ` (${r.model})` : ''}: <b>{r.important ? 'send' : 'leave out'}</b>{r.p_important !== null ? ` ${pct(r.p_important)}` : ''}</>
              : r.mode === 'offline' ? 'Laya not asked' : 'Laya did not answer'}</span>
            {agents.length > 0 && (r.important || r.inv_id) && <span>· {agents.join(', ')}</span>}
            {r.inv_status && <span>· agents {r.inv_status}</span>}
            {r.mode === 'rerun' && <span>· asked again</span>}
          </div>
          {r.headline && <div className="small trace-headline">{r.headline}</div>}
        </div>
      </button>
      {open && <div className="change-body"><Trace id={r.id} names={names} onOpen={onOpen} /></div>}
    </li>
  )
}

export default function PipelineAdmin() {
  const [params, setParams] = useSearchParams()
  const view = params.get('view') === 'news' ? 'news' : 'changes'
  const ag = usePoll((s) => api.agents(s), [])
  const names = Object.fromEntries((ag.data?.items ?? []).map((a) => [a.id, a.name]))
  return (
    <>
      <div className="page-head">
        <div>
          <h1>Pipeline</h1>
          {view === 'changes'
            ? <p>Every change story from trigger to answer: what the detectors found, the card sent to Laya for one colleague, what Laya said (next to the rules and the labels), the specialist agents it called and what each wrote, and the lead agent's full response with the evidence it read. Open a story to see each step.</p>
            : <p>Every news item through Laya: is it about power, what about, when, how important, where, and which data it could move; then whether the agents check the data and who is told. When they check, the news analyst and the specialists say whether the news already shows in the data, or what it will change. Open an item to see each step.</p>}
        </div>
        <div className="seg">
          <button className={view === 'changes' ? 'on' : ''} onClick={() => setParams({})}><Radar /> Change stories</button>
          <button className={view === 'news' ? 'on' : ''} onClick={() => setParams({ view: 'news' })}><Newspaper /> News</button>
        </div>
      </div>
      {view === 'news' ? <NewsPipeline names={names} /> : <Stories names={names} />}
    </>
  )
}

function Stories({ names }: { names: Record<string, string> }) {
  const [params] = useSearchParams()
  const [show, setShow] = useState<PipelineShow>('all')
  const [open, setOpen] = useState<number | null>(Number(params.get('story')) || null)   // ?story=<id>: deep link from market-radar
  const list = usePoll((s) => api.pipeline(show, s), [show], 30000)
  const counts = list.data?.counts
  const openTrace = (id: number) => { setShow('all'); setOpen(id); list.refresh() }
  return (
    <>
      <div className="toolbar" style={{ marginBottom: 10 }}>
        <div className="seg">
          {SHOW.map((s) => (
            <button key={s.id} className={show === s.id ? 'on' : ''} onClick={() => { setShow(s.id); setOpen(null) }}>
              {s.label}{counts ? ` (${counts[s.id]})` : ''}
            </button>
          ))}
        </div>
        {list.data && <span className="small muted">Laya now: {list.data.laya.model} ({list.data.laya.api}), {list.data.laya.mode} mode</span>}
      </div>
      <ErrorNote error={list.error} />
      {list.data && list.data.items.length === 0 && <div className="empty-state"><b>Nothing here yet</b>Stories appear when the detectors find changes for a colleague.</div>}
      <ul className="list trace-list">
        {list.data?.items.map((r) => (
          <Row key={r.id} r={r} open={open === r.id} names={names} onToggle={() => setOpen(open === r.id ? null : r.id)} onOpen={openTrace} />
        ))}
      </ul>
    </>
  )
}
