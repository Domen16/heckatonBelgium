/* Admin -> Pipeline -> News: every news item through Laya. The item, the card Laya read, its classification (about
   power? topic, timing, importance, region, the data it could move) next to the labels, the decision (check the data?
   who is told?), the agents it called and what each wrote, and the lead's answer: is the news already in the data, or
   what will it change. "Ask Laya again" classifies the item afresh as a new trace; nothing from this page reaches an
   inbox. */
import { useEffect, useMemo, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { Bell, Bot, Check, ExternalLink, FileText, Microscope, Newspaper, Play, RotateCw, Scale, Sparkles, TriangleAlert, X } from 'lucide-react'
import { api, type ChatSource, type NewsAnswer, type NewsLayaLabels, type NewsPipelineRow, type NewsPipelineShow, type NewsPipelineTrace } from '../api'
import { AgentCard, ConclusionView, EvidenceList } from '../components/Analysis'
import { CiteContext } from '../components/chat/Cite'
import { Step } from '../components/TraceStep'
import { Badge, ErrorNote, type StatusKind } from '../components/ui'
import { fmtAgo, fmtDayTime, fmtSpan } from '../format'
import { usePoll } from '../hooks'

const SHOW: { id: NewsPipelineShow; label: string }[] = [
  { id: 'all', label: 'All' },
  { id: 'power', label: 'About power' },
  { id: 'inspect', label: 'Check the data' },
  { id: 'investigated', label: 'With agents' },
]
const MODE: Record<string, string> = {
  shadow: 'Shadow mode: classified, and the data checked when Laya said so; nothing was sent to an inbox.',
  live: 'Live mode: the colleagues Laya picked got a news alert.',
  rerun: 'Asked again by hand from this page; nothing was sent to an inbox.',
}
const TIMING: Record<string, string> = { now: 'already happened', future: 'announced for later', background: 'background' }
const REGION: Record<string, string> = { BE: 'Belgium', neighbours: 'a neighbour', EU: 'EU / Europe', elsewhere: 'elsewhere' }
const IMPORTANCE = ['none', 'low', 'medium', 'high']
const IMP_KIND: Record<string, StatusKind> = { high: 'serious', medium: 'warning', low: 'neutral', none: 'neutral' }
const IMPACT: Record<string, [StatusKind, string]> = {
  'already visible': ['warning', 'in the data'], expected: ['neutral', 'expected in the data'],
  'none visible': ['good', 'not in the data'], unclear: ['neutral', 'impact unclear'],
}
const pct = (v: number | null | undefined) => (v === null || v === undefined ? '–' : `${Math.round(v * 100)}%`)

/** Laya's choice for one question, with how sure it was. */
function choice(a: NewsAnswer | undefined, text: Record<string, string> = {}) {
  if (!a?.choice) return <span className="muted">–</span>
  const p = a.probabilities?.[a.choice]
  return <>{text[a.choice] ?? a.choice}{p !== undefined && <span className="muted"> · {pct(p)}</span>}</>
}

function Bars({ rows, cut }: { rows: { key: string; name: string; p: number; on: boolean; title?: string }[]; cut: number }) {
  return (
    <div className="prob-list">
      {rows.map((r) => (
        <div className="prob-row" key={r.key} title={r.title ?? `${r.name}: ${pct(r.p)}`}>
          <span className="prob-name">{r.name}</span>
          <span className="prob-track">
            <span className={`prob-fill ${r.on ? 'on' : ''}`} style={{ width: `${Math.max(r.p * 100, 1)}%` }} />
            <span className="prob-cut" style={{ left: `${cut * 100}%` }} />
          </span>
          <span className="prob-val">{pct(r.p)}</span>
        </div>
      ))}
    </div>
  )
}

/** A label in the same words as Laya's answer. */
function labelCells(l: NewsLayaLabels | undefined, roleNames: Record<string, string>) {
  if (!l) return null
  if (!l.power) return { power: 'no', topic: '–', timing: '–', importance: '–', region: '–', cats: '–', inspect: '–', roles: '–' }
  return {
    power: 'yes', topic: l.topic ?? '–', timing: TIMING[l.timing ?? ''] ?? l.timing ?? '–',
    importance: l.importance !== undefined ? IMPORTANCE[l.importance] ?? String(l.importance) : '–',
    region: REGION[l.region ?? ''] ?? l.region ?? '–', cats: (l.categories ?? []).join(', ') || 'none',
    inspect: l.inspect ? 'yes' : 'no', roles: (l.roles ?? []).map((r) => roleNames[r] ?? r).join(', ') || 'nobody',
  }
}

function Trace({ id, names, onOpen }: { id: number; names: Record<string, string>; onOpen: (id: number) => void }) {
  const [polling, setPolling] = useState(false)
  const t = usePoll((s) => api.pipelineNewsTrace(id, s), [id], polling ? 4000 : undefined)
  const [busyMsg, setBusyMsg] = useState<string | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const d: NewsPipelineTrace | null = t.data ?? null
  const inv = d?.investigations[0] ?? null
  const running = !!d?.investigations.some((i) => i.status === 'queued' || i.status === 'running')
  useEffect(() => { setPolling(running) }, [running])
  const sources = useMemo(() => new Map<number, ChatSource>((inv?.sources ?? []).map((s) => [s.n, s])), [inv?.sources])

  const rerun = async () => {
    setErr(null); setBusyMsg('Asking Laya on the same item (5–20 s)…')
    try { const r = await api.pipelineNewsRerun(id); onOpen(r.id) } catch (e) { setErr(e instanceof Error ? e.message : String(e)) } finally { setBusyMsg(null) }
  }
  const investigate = async () => {
    setErr(null)
    try { await api.pipelineNewsInvestigate(id); setPolling(true); t.refresh() } catch (e) { setErr(e instanceof Error ? e.message : String(e)) }
  }

  if (!d) return <div className="trace"><ErrorNote error={t.error} />{!t.error && <div className="thinking-line"><span className="spinner" /> Loading the trace…</div>}</div>
  const dec = d.decision
  const it = d.item
  const ans = dec.answers ?? {}
  const roleNames = Object.fromEntries(dec.roles.map((r) => [r.profile_id, r.label ?? r.profile_id]))
  const claude = labelCells(d.labels.find((l) => l.labeler === 'claude')?.labels, roleNames)
  const human = labelCells(d.labels.find((l) => l.labeler !== 'claude')?.labels, roleNames)
  const cats = Object.entries(dec.categories).sort((a, b) => b[1] - a[1])
  const told = dec.roles.filter((r) => r.notify)
  const plan = inv?.plan ?? dec.agents
  const layaCells = dec.power ? {
    power: <>yes <span className="muted">· {pct(dec.p_power)}{it?.scope && it.scope !== 'general' ? `, and a ${it.scope} source` : ''}</span></>,
    topic: choice(ans.news_topic), timing: choice(ans.news_timing, TIMING),
    importance: <>{dec.importance ?? '–'}{ans.news_importance?.score !== undefined && <span className="muted"> · {Number(ans.news_importance.score).toFixed(2)} of 3</span>}</>,
    region: choice(ans.news_region, REGION), cats: cats.filter(([, p]) => p >= d.cut).map(([c]) => c).join(', ') || 'none',
    inspect: <>{dec.inspect ? 'yes' : 'no'} <span className="muted">· {pct(dec.p_inspect)}</span></>,
    roles: told.map((r) => r.label).join(', ') || 'nobody',
  } : { power: <>no <span className="muted">· {pct(dec.p_power)}</span></>, topic: '–', timing: '–', importance: '–', region: '–', cats: '–', inspect: '–', roles: '–' }
  const ROWS: [keyof typeof layaCells, string][] = [['power', 'About power'], ['topic', 'Topic'], ['timing', 'Timing'], ['importance', 'Importance'],
    ['region', 'Region'], ['cats', 'Data it could move'], ['inspect', 'Check the data'], ['roles', 'Tell']]
  const fullResponse = inv ? {
    status: inv.status, provider: inv.provider, model: inv.model, plan: inv.plan, conclusion: inv.conclusion, checks: inv.checks,
    agents: (inv.agents ?? []).map((a) => ({ id: a.id, name: a.name, question: a.question, evidence: a.evidence, model: a.model, ms: a.ms, error: a.error, text: a.text })),
    evidence: (inv.evidence ?? []).map((e) => ({ cite: e.cite, title: e.title, requested_by: e.requested_by, text: e.text })),
  } : null

  return (
    <CiteContext.Provider value={{ sources, flash: () => undefined }}>
      <div className="trace">
        <div className="toolbar trace-actions">
          <button className="btn tiny primary" onClick={rerun} disabled={!!busyMsg || running}><RotateCw /> Ask Laya again</button>
          {!running && <button className="btn tiny" onClick={investigate} disabled={!!busyMsg}><Play /> {inv ? 'Check the data again' : 'Have the agents check the data'}</button>}
          <span className="small muted">Results show up here as a new trace; nothing reaches an inbox.</span>
          {busyMsg && <span className="small"><span className="spinner" /> {busyMsg}</span>}
          {err && <span className="small warn-line">{err}</span>}
        </div>

        <Step n={1} icon={<Newspaper />} title="The news" sub={it ? `${it.source}${it.published_at ? ` · ${fmtDayTime(it.published_at)}` : ''}` : undefined}>
          {it ? (
            <div className="trace-lead">
              <div><b>{it.title}</b>{it.url && <> <a href={it.url} target="_blank" rel="noreferrer" className="small"><ExternalLink aria-hidden style={{ width: 12, height: 12 }} /> source</a></>}</div>
              <div className="small muted">{it.scope ?? 'unknown'} source · {it.language ?? '?'}{it.published_at ? ` · published ${fmtAgo(it.published_at)}` : ''}</div>
              {it.summary && <p className="small">{it.summary.length > 700 ? `${it.summary.slice(0, 700)}…` : it.summary}</p>}
            </div>
          ) : <p className="small muted">The item is gone.</p>}
        </Step>

        <Step n={2} icon={<FileText />} title="Sent to Laya" sub={`${fmtDayTime(dec.created_at)} · ${fmtAgo(dec.created_at)}`}>
          <p className="small muted">{MODE[dec.mode] ?? dec.mode} First one question (is it about electricity or energy?); the rest only when it is, or when the source is an energy, regulator or TSO one.</p>
          <details><summary className="small">The card Laya read ({dec.card.length.toLocaleString()} characters)</summary><pre className="card-text">{dec.card}</pre></details>
        </Step>

        <Step n={3} icon={<Sparkles />} title="What Laya said" sub={`${dec.model ?? 'Laya'}${dec.latency_ms ? ` · ${fmtSpan(dec.latency_ms / 1000)}` : ''}`}>
          {dec.error && <p className="small warn-line"><TriangleAlert aria-hidden /> {dec.error}</p>}
          <div className="table-wrap">
            <table className="data small">
              <thead><tr><th /><th>Laya</th>{claude && <th>Claude's label</th>}{human && <th>Colleague's label</th>}</tr></thead>
              <tbody>
                {ROWS.map(([k, name]) => (
                  <tr key={k}><td>{name}</td><td>{layaCells[k]}</td>{claude && <td>{claude[k]}</td>}{human && <td>{human[k]}</td>}</tr>
                ))}
              </tbody>
            </table>
          </div>
          {dec.power && cats.length > 0 && <>
            <div className="small muted" style={{ marginTop: 10 }}>Data it could move in Belgium (the line: {pct(d.cut)})</div>
            <Bars cut={d.cut} rows={cats.map(([c, p]) => ({ key: c, name: c, p, on: p >= d.cut, title: `${d.categories[c] ?? c}: ${pct(p)}` }))} />
          </>}
          {dec.power && dec.roles.length > 0 && <>
            <div className="small muted" style={{ marginTop: 10 }}>Tell this colleague now? (highlighted: told)</div>
            <Bars cut={d.cut} rows={[...dec.roles].sort((a, b) => b.p - a.p).map((r) => ({ key: r.profile_id, name: r.label ?? r.profile_id, p: r.p, on: r.notify }))} />
          </>}
          {dec.answers && <details style={{ marginTop: 6 }}><summary className="small">Every answer with its probabilities</summary><pre className="card-text">{JSON.stringify(dec.answers, null, 2)}</pre></details>}
        </Step>

        <Step n={4} icon={<Scale />} title="Decision" sub={dec.power ? (dec.inspect ? 'check the data' : 'no check') : 'not about power: stops here'}>
          {dec.power ? <>
            <ul className="check-list small">
              {d.checks.map((c) => <li key={c.label} className={c.ok ? 'ok' : 'no'}>{c.ok ? <Check aria-hidden /> : <X aria-hidden />}{c.label}</li>)}
            </ul>
            <p className="small">{dec.inspect ? <><b>The agents check the data</b>: {TIMING[dec.timing ?? ''] === 'announced for later' ? 'what it will change, when and by how much.' : 'whether it already shows, where and how much.'}</> : 'The data is not checked: not every condition holds.'}</p>
            <p className="small"><Bell aria-hidden style={{ width: 13, height: 13, verticalAlign: -2 }} /> {told.length ? <>Told: <b>{told.map((r) => r.label).join(', ')}</b>.</> : 'Nobody is told.'} <span className="muted">{d.notify_rule}</span></p>
            {d.alerts.length > 0
              ? <p className="small">News alerts sent: {d.alerts.map((a) => `${a.label ?? a.profile_id} (${fmtAgo(a.created_at)})`).join(', ')}</p>
              : <p className="small muted">{dec.mode === 'live' ? 'No alert was sent (none picked, or over the daily cap).' : 'No alerts: not in live mode.'}</p>}
          </> : <p className="small muted">Laya was {pct(dec.p_power)} sure it is about electricity or energy, under the line of {pct(d.cut)}, and it is a general news source, so nothing else was asked.</p>}
        </Step>

        <Step n={5} icon={<Bot />} title="Agents called"
          sub={inv ? `${inv.trigger === 'auto' ? 'started on their own' : 'started by hand'}${inv.provider ? ` · ${inv.provider}` : ''} · ${inv.status}` : 'none yet'}>
          {plan.length > 0 && (
            <ul className="plan">
              {plan.map((p) => (
                <li key={p.id}><Bot aria-hidden /><b>{names[p.id] ?? p.id}</b><span className="muted"> gets {p.evidence.join(', ') || 'the graph'}</span>
                  {p.question && <div className="small">“{p.question}”</div>}</li>
              ))}
            </ul>
          )}
          {!inv && <p className="small muted">{dec.inspect ? 'No check ran for this decision yet.' : 'No check: Laya did not ask for one.'} "Have the agents check the data" starts one anyway.</p>}
          {running && <div className="thinking-line"><span className="spinner" /> {(plan.length ? plan : [{ id: 'news' }]).map((p) => names[p.id] ?? p.id).join(', ')} {inv?.status === 'queued' ? 'are queued' : 'are reading the data'}… (about a minute)</div>}
          {inv?.status === 'failed' && <p className="small warn-line"><TriangleAlert aria-hidden /> The check failed: {inv.error}</p>}
          {inv?.agents && inv.agents.length > 0 && !running && <ul className="agent-list">{inv.agents.map((a) => <AgentCard key={a.id} a={a} defaultOpen />)}</ul>}
        </Step>

        <Step n={6} icon={<Microscope />} title="Full response" sub={inv?.finished_at ? `${inv.model ?? ''} · ${fmtAgo(inv.finished_at)}` : undefined}>
          {inv?.status === 'done' && inv.conclusion ? <ConclusionView inv={inv} names={names} /> : <p className="small muted">{running ? 'Waiting for the agents.' : 'No response yet.'}</p>}
          {inv?.evidence && inv.evidence.length > 0 && !running && <EvidenceList items={inv.evidence} />}
          {fullResponse && <details><summary className="small">The full response as JSON</summary><pre className="card-text">{JSON.stringify(fullResponse, null, 2)}</pre></details>}
          {d.investigations.length > 1 && (
            <p className="small muted">Earlier checks of this decision: {d.investigations.slice(1).map((i) => `${i.status}${i.conclusion?.headline ? ` (“${i.conclusion.headline}”)` : ''}, ${fmtAgo(i.created_at)}`).join('; ')}</p>
          )}
        </Step>

        {d.others.length > 0 && (
          <p className="small muted trace-more">Other traces of this item:{' '}
            {d.others.map((o, i) => (
              <span key={o.id}>{i > 0 && ', '}<button className="link-btn" onClick={() => onOpen(o.id)}>
                {o.mode}: {o.power ? `${o.importance ?? '?'} importance, ${o.inspect ? 'check' : 'no check'}` : 'not about power'}, {fmtAgo(o.created_at)}</button></span>
            ))}
          </p>
        )}
      </div>
    </CiteContext.Provider>
  )
}

function Row({ r, open, names, onToggle, onOpen }: { r: NewsPipelineRow; open: boolean; names: Record<string, string>; onToggle: () => void; onOpen: (id: number) => void }) {
  const told = r.roles.filter((x) => x.notify)
  const impact = r.impact ? IMPACT[r.impact] : null
  return (
    <li className={`alert-item trace-item ${open ? 'open' : ''}`}>
      <button className="row-btn" onClick={onToggle} aria-expanded={open}>
        <span className="ico">{r.inv_id ? <Microscope /> : r.power ? <Sparkles /> : <Newspaper />}</span>
        <div className="body">
          <div className="title">{r.title}</div>
          <div className="meta">
            <span>{fmtAgo(r.created_at)}</span>
            <span>· {r.source}</span>
            {r.power
              ? <>
                  <span>· {r.topic ?? '?'}, {TIMING[r.timing ?? ''] ?? r.timing ?? '?'}, {REGION[r.region ?? ''] ?? r.region ?? '?'}</span>
                  {r.importance && <span>· <Badge kind={IMP_KIND[r.importance] ?? 'neutral'}>{r.importance}</Badge></span>}
                  <span>· {r.inspect ? <b>check the data</b> : 'no check'}{r.p_inspect !== null ? ` ${pct(r.p_inspect)}` : ''}</span>
                  {told.length > 0 && <span title={told.map((x) => x.label).join(', ')}>· tell {told.length > 2 ? `${told.length} colleagues` : told.map((x) => x.label).join(', ')}</span>}
                </>
              : <span>· not about power {pct(r.p_power)}</span>}
            {r.error && <span className="warn-line">· {r.error.slice(0, 60)}</span>}
            {r.inv_status && <span>· agents {r.inv_status}{r.agents.length ? ` (${r.agents.map((a) => names[a.id] ?? a.id).join(', ')})` : ''}</span>}
            {impact && <span>· <Badge kind={impact[0]}>{impact[1]}</Badge></span>}
            {r.alerts > 0 && <span>· {r.alerts} alert{r.alerts === 1 ? '' : 's'} sent</span>}
            {r.mode === 'rerun' && <span>· asked again</span>}
          </div>
          {r.headline && <div className="small trace-headline">{r.headline}</div>}
        </div>
      </button>
      {open && <div className="change-body"><Trace id={r.id} names={names} onOpen={onOpen} /></div>}
    </li>
  )
}

export default function NewsPipeline({ names }: { names: Record<string, string> }) {
  const [show, setShow] = useState<NewsPipelineShow>('all')
  const [params] = useSearchParams()
  const [open, setOpen] = useState<number | null>(Number(params.get('item')) || null)   // ?view=news&item=<id>: deep link
  const list = usePoll((s) => api.pipelineNews(show, s), [show], 30000)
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
        {list.data && <span className="small muted">
          Laya on news: {list.data.enabled ? `${list.data.mode} mode` : 'off'}{list.data.waiting ? ` · ${list.data.waiting} new item${list.data.waiting === 1 ? '' : 's'} waiting (every 3 minutes)` : ' · all new items classified'}
        </span>}
      </div>
      <ErrorNote error={list.error} />
      {list.data && list.data.items.length === 0 && <div className="empty-state"><b>Nothing here yet</b>News items appear once Laya has classified them (every 3 minutes, the newest first).</div>}
      <ul className="list trace-list">
        {list.data?.items.map((r) => (
          <Row key={r.id} r={r} open={open === r.id} names={names} onToggle={() => setOpen(open === r.id ? null : r.id)} onOpen={openTrace} />
        ))}
      </ul>
    </>
  )
}
