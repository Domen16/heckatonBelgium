/* Laya: the local model that triages each change story per colleague and routes it to specialist agents with chosen
   evidence. This page sets its mode, shows how it compares with the rules and with labels (per model, and the fitted
   model on held-out cards), and is where colleagues label its decisions (the gold standard it is judged on and
   trained towards). */
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { Bot, Check, RotateCw, Sparkles, X } from 'lucide-react'
import { api, type LayaDecisionRow, type LayaRaw, type LayaResp, type LayaVs, type NewsFit, type PlanItem } from '../api'
import { LayaProbs, parseRaw } from '../components/LayaProbs'
import { DETECTOR_LABEL, rarityText } from '../components/Changes'
import { Badge, Card, ErrorNote } from '../components/ui'
import { fmtAgo, fmtNum } from '../format'
import { usePoll } from '../hooks'

const MODES: { id: LayaResp['status']['mode']; label: string; text: string }[] = [
  { id: 'rules', label: 'Rules only', text: 'Laya is not asked. The rarity rules decide; agents are picked by graph category.' },
  { id: 'shadow', label: 'Shadow', text: 'The rules decide who is told. Laya decides too, and its answer is stored next to them to be measured.' },
  { id: 'live', label: 'Live', text: 'Laya decides who is told, which agents look and what evidence they get. If it does not answer, the rules decide.' },
]

const pct = (v: number | null | undefined) => (v === null || v === undefined ? '–' : `${Math.round(v * 100)}%`)
const NEWS_MODES: { id: LayaResp['news']['mode']; label: string; text: string }[] = [
  { id: 'off', label: 'Off', text: 'Laya does not read the news.' },
  { id: 'shadow', label: 'Shadow', text: 'Every new item is classified, and the agents check the data when Laya says so; nothing is sent.' },
  { id: 'live', label: 'Live', text: 'As shadow, and the colleagues Laya picks get a news alert.' },
]

/** The fitted news heads on held-out items, next to the shipped model on the same items. */
function NewsFitCard({ srv, roles }: { srv: NonNullable<LayaResp['status']['server']>; roles: Record<string, string | null> }) {
  const n = srv.fit?.news
  const z = srv.zero_shot_news ?? null
  if (!n) return null
  const newsHeads = Object.entries(srv.fit?.fit?.heads ?? {}).filter(([q]) => q.startsWith('news_'))
  const roleName = (id: string) => roles[id] ?? id.slice(0, 8)
  const line = (label: string, zv: string, nv: string) => <tr><td>{label}</td>{z && <td className="num">{zv}</td>}<td className="num"><b>{nv}</b></td></tr>
  const prf = (x: NewsFit['inspect'] | undefined) => (x ? `${pct(x.precision)} / ${pct(x.recall)}` : '–')
  return (
    <Card title="Laya on news, on items it was not fitted on"
      foot={<>{n.items} held-out news items labelled by Claude ({n.inspect.positives} worth a check, {n.power.positives} about power). Precision / recall: of what Laya says yes to, right; of the yes items, found. "Strict rule" is the check decision the app makes (every condition must hold).</>}>
      <div className="table-wrap">
        <table className="data">
          <thead><tr><th />{z && <th className="num">Shipped</th>}<th className="num">{srv.id}</th></tr></thead>
          <tbody>
            {line('About power (accuracy)', pct(z?.power_accuracy), pct(n.power_accuracy))}
            {line('Topic', pct(z?.topic_accuracy), pct(n.topic_accuracy))}
            {line('Timing', pct(z?.timing_accuracy), pct(n.timing_accuracy))}
            {line('Region', pct(z?.region_accuracy), pct(n.region_accuracy))}
            {line('Importance (exact)', pct(z?.importance_accuracy), pct(n.importance_accuracy))}
            {line('Data it could move (P / R)', prf(z?.categories), prf(n.categories))}
            {line('Check the data (P / R)', prf(z?.inspect), prf(n.inspect))}
            {line('Check, strict rule (P / R)', prf(z?.inspect_strict_rule), prf(n.inspect_strict_rule))}
            {line('Who to tell (P / R)', prf(z?.roles), prf(n.roles))}
            {line('Seconds per item', z?.median_seconds == null ? '–' : `${z.median_seconds}`, n.median_seconds == null ? '–' : `${n.median_seconds}`)}
          </tbody>
        </table>
      </div>
      {newsHeads.length > 0 && (
        <details style={{ marginTop: 8 }}>
          <summary className="small">Each news question: the shipped model against the fitted head, in cross-validation on the training items</summary>
          <div className="table-wrap">
            <table className="data small">
              <thead><tr><th>Question</th><th className="num">Items</th><th className="num">Shipped</th><th className="num">Fitted head</th><th>Serving</th></tr></thead>
              <tbody>
                {newsHeads.map(([q, h]) => (
                  <tr key={q}><td>{q.startsWith('news_role_') ? `tell: ${roleName(q.slice(10))}` : q.replace('news_', '').replace('cat_', 'moves: ')}</td>
                    <td className="num">{h.examples ?? '–'}</td><td className="num">{pct(h.engine_accuracy)}</td><td className="num">{pct(h.cv_accuracy)}</td>
                    <td>{h.used_by_auto ? 'fitted head' : 'shipped model'}</td></tr>
                ))}
              </tbody>
            </table>
          </div>
        </details>
      )}
    </Card>
  )
}
const LABELLER: Record<string, string> = { claude: 'Claude (teacher)', human: 'Colleagues (gold)', thumb: 'Thumbs on alerts' }
const LABELLERS = ['human', 'claude', 'thumb']

function Stats({ d }: { d: LayaResp }) {
  const model = d.status.model ?? 'Laya'
  const cur = d.stats.models.find((m) => m.who === d.status.model)
  const rules = d.stats.models.find((m) => m.who === 'rules')
  const older = d.stats.models.filter((m) => m.who !== 'rules' && m.who !== d.status.model)
  const olderN = older.reduce((a, m) => a + m.n, 0)
  const order = [...(cur ? [cur] : []), ...older, ...(rules ? [rules] : [])]
  const rows = order.flatMap((m) => LABELLERS.filter((l) => m.vs[l]).map((l) => ({ m, l, v: m.vs[l] })))
  const name = (who: string) => who === 'rules' ? 'Rules' : who === d.status.model ? `Laya (${who})` : `Laya (${who}, earlier)`
  return (
    <>
      <div className="grid tiles">
        <div className="tile"><div className="tile-label">Decisions</div><div className="tile-value">{fmtNum(d.stats.decisions)}</div>
          <div className="tile-sub">{fmtNum(cur?.n ?? 0)} by {model}{olderN ? `, ${fmtNum(olderN)} by earlier models` : ''}, {fmtNum(rules?.n ?? 0)} by the rules</div></div>
        <div className="tile"><div className="tile-label">Says important</div><div className="tile-value">{cur?.n ? pct(cur.important / cur.n) : '–'}</div>
          <div className="tile-sub">{cur?.n ? `${model}, of the ${fmtNum(cur.n)} stories it saw (some below the rarity setting)` : `no decisions by ${model} yet: they come with new stories`}</div></div>
        <div className="tile"><div className="tile-label">Agrees with the rules</div><div className="tile-value">{pct(cur?.agree_rules)}</div>
          <div className="tile-sub">{cur?.n ? 'important or not, on the same stories' : `${model} has not decided yet`}</div></div>
        <div className="tile"><div className="tile-label">Labels</div><div className="tile-value">{fmtNum(Object.values(d.stats.labels).reduce((a, b) => a + b, 0))}</div>
          <div className="tile-sub">{['claude', 'human', 'thumb'].map((k) => `${d.stats.labels[k] ?? 0} ${k === 'human' ? 'colleagues' : k === 'thumb' ? 'thumbs' : 'Claude'}`).join(', ')}</div></div>
      </div>
      {rows.length > 0 && (
        <div className="table-wrap" style={{ marginTop: 12 }}>
          <table className="data">
            <thead><tr><th>Decided by</th><th>Against</th><th className="num">Cards</th><th className="num">Same answer</th><th className="num">Precision</th>
              <th className="num">Recall</th><th className="num">Says important</th><th className="num">Same agents (F1)</th></tr></thead>
            <tbody>{rows.map(({ m, l, v }) => (
              <tr key={`${m.who}-${l}`} className={m.who === d.status.model ? '' : 'muted'}>
                <td>{name(m.who)}</td><td>{LABELLER[l] ?? l}</td><td className="num">{fmtNum(v.n)}</td>
                <td className="num">{pct(v.accuracy)}</td><td className="num">{pct(v.precision)}</td><td className="num">{pct(v.recall)}</td>
                <td className="num">{pct(v.said_important)} <span className="muted">of {pct(v.gold_important)}</span></td><td className="num">{pct(v.agents_f1)}</td></tr>
            ))}</tbody>
          </table>
          <p className="small muted" style={{ marginTop: 6 }}>The rules are scored on every labelled card, each Laya model only on the cards it decided. "Says important" is next to how often the labels say so. Same agents counts stories both call important.</p>
        </div>
      )}
    </>
  )
}

/** The fitted Laya against the rules on the same held-out cards (training/laya/fit_laya.py). */
function FitCard({ d }: { d: LayaResp }) {
  const srv = d.status.server
  const fit = srv?.fit
  if (!srv) return null
  if (!fit) return <Card title="Fitted Laya"><p className="small muted">{srv.id} is serving without fit results; run <code>training/laya/fit_laya.py</code>.</p></Card>
  const r: LayaVs = d.heldout_rules
  const f = fit.fit
  const shipped = f ? f.kept.filter((q) => !f.serving.includes(q)) : []
  const line = (label: string, rv: string, lv: string) => <tr><td>{label}</td><td className="num">{rv}</td><td className="num"><b>{lv}</b></td></tr>
  return (
    <Card title="Fitted Laya against the rules, on cards it was not fitted on"
      foot={<>
        {fit.items} held-out cards labelled by Claude; colleagues' labels will be the real test.
        {f && <> Fitted on {f.n_fit} cards and calibrated on {f.n_calibrate}, in {Math.round(f.seconds / 60)} min on {fit.device}{srv.fitted_at ? `, ${fmtAgo(srv.fitted_at)}` : ''}.
          {' '}{f.serving.length} of {f.kept.length} questions use the fitted head{shipped.length ? `; ${shipped.map((q) => q.replace('agent_', '')).join(', ')} still uses the shipped model, as its head did not beat it` : ''}.</>}
      </>}>
      <div className="table-wrap">
        <table className="data">
          <thead><tr><th /><th className="num">Rules</th><th className="num">{srv.id}</th></tr></thead>
          <tbody>
            {line('Cards', fmtNum(r.n), fmtNum(fit.items))}
            {line('Right about sending it', pct(r.accuracy), pct(fit.important_accuracy))}
            {line('Of what it sends, important (precision)', pct(r.precision), pct(fit.important_precision))}
            {line('Of the important ones, sent (recall)', pct(r.recall), pct(fit.important_recall))}
            {line(`Says important (the labels: ${pct(fit.gold_important)})`, pct(r.said_important), pct(fit.said_important))}
            {line('Right specialists (F1)', '–', pct(fit.agents_f1))}
            {line('Score error (0–100)', '–', fit.score_mae === null ? '–' : `${fit.score_mae}`)}
            {line('Seconds per card', 'instant', fit.median_seconds === null ? '–' : `${fit.median_seconds}`)}
          </tbody>
        </table>
      </div>
    </Card>
  )
}

function LabelRow({ d, names, agentP, onDone }: { d: LayaDecisionRow; names: Record<string, string>; agentP: number; onDone: () => void }) {
  const [open, setOpen] = useState(false)
  const full = usePoll((s) => (open ? api.layaDecision(d.id, s) : Promise.resolve(null)), [open, d.id])
  const [important, setImportant] = useState<boolean | null>(d.labels.human?.important ?? null)
  const [picked, setPicked] = useState<string[]>((d.labels.human?.agents ?? d.labels.claude?.agents ?? d.agents).map((a) => a.id))
  const [reason, setReason] = useState(d.labels.human?.reason ?? '')
  const [retry, setRetry] = useState<{ text: string; raw?: LayaRaw | null } | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const plans: Record<string, PlanItem> = Object.fromEntries([...(d.labels.claude?.agents ?? []), ...d.agents].map((p) => [p.id, p]))
  const save = async () => {
    if (important === null) return
    setErr(null)
    try {
      await api.layaLabel(d.id, { important, reason: reason || null,
        agents: important ? picked.map((id) => plans[id] ?? { id, evidence: [], question: '' }) : [] })
      onDone()
    } catch (e) { setErr(e instanceof Error ? e.message : String(e)) }
  }
  const again = async () => {
    setRetry({ text: 'Asking Laya…' })
    try {
      const r = await api.layaRetry(d.id)
      setRetry({ text: `${r.answer.important ? 'Important' : 'Not important'} (${r.answer.score}) in ${(r.latency_ms / 1000).toFixed(1)} s: ${r.answer.reason}. Agents: ${r.answer.agents.map((a) => names[a.id] ?? a.id).join(', ') || 'none'}`,
                 raw: parseRaw(r.raw) })
    } catch (e) { setRetry({ text: e instanceof Error ? e.message : String(e) }) }
  }
  const verdict = (imp: boolean | undefined) => imp === undefined ? <span className="muted">–</span> : imp ? <Badge kind="good">Yes</Badge> : <Badge kind="neutral">No</Badge>
  return (
    <li className={`alert-item label-item ${open ? 'open' : ''}`}>
      <button className="row-btn" onClick={() => setOpen(!open)} aria-expanded={open}>
        <span className="ico"><Sparkles /></span>
        <div className="body">
          <div className="title">{d.title ?? `Finding ${d.finding_id}`}</div>
          <div className="meta">
            <span>{d.profile_label ?? 'no profile'}</span>
            {d.detector && <span>· {DETECTOR_LABEL[d.detector] ?? d.detector}</span>}
            {d.every_days !== null && <span>· {rarityText(d.every_days, d.beyond)}</span>}
            <span>· {d.source === 'laya' ? 'Laya' : 'rules'}: {d.important ? 'important' : 'not important'}{d.score !== null ? ` (${d.score})` : ''}</span>
            <span>· rules: {d.rules_important ? 'important' : 'not'}</span>
            {d.labels.claude && <span>· Claude: {d.labels.claude.important ? 'important' : 'not'}</span>}
            {d.labels.human && <span>· labelled</span>}
          </div>
        </div>
      </button>
      {open && (
        <div className="change-body label-body">
          <div className="table-wrap">
            <table className="data small">
              <thead><tr><th /><th>Important</th><th>Agents</th><th>Why</th></tr></thead>
              <tbody>
                <tr><td>{d.source === 'laya' ? `Laya (${d.model})` : 'Rules'}</td><td>{verdict(d.important)}</td><td>{d.agents.map((a) => names[a.id] ?? a.id).join(', ') || '–'}</td><td>{d.reason}</td></tr>
                {d.labels.claude && <tr><td>Claude</td><td>{verdict(d.labels.claude.important)}</td><td>{(d.labels.claude.agents ?? []).map((a) => names[a.id] ?? a.id).join(', ') || '–'}</td><td>{d.labels.claude.reason}</td></tr>}
                {d.labels.thumb && <tr><td>Thumb on the alert</td><td>{verdict(d.labels.thumb.important)}</td><td>–</td><td /></tr>}
              </tbody>
            </table>
          </div>
          {(() => { const r = parseRaw(full.data?.raw); return r ? <LayaProbs r={r} agentP={agentP} names={names} /> : null })()}
          <details style={{ margin: '8px 0' }}><summary className="small">The card Laya read</summary>
            <pre className="card-text">{full.data?.card ?? 'Loading…'}</pre>
            {full.data?.raw && <><div className="small muted">Raw answer ({fmtNum(full.data.latency_ms)} ms):</div><pre className="card-text">{full.data.raw}</pre></>}
          </details>
          <div className="label-form">
            <div className="seg">
              <button className={important === true ? 'on' : ''} onClick={() => setImportant(true)}><Check /> Important for this colleague</button>
              <button className={important === false ? 'on' : ''} onClick={() => setImportant(false)}><X /> Not important</button>
            </div>
            {important && (
              <div className="chip-row">
                <span className="small muted">Agents who should look:</span>
                {Object.entries(names).map(([id, n]) => (
                  <span key={id} role="button" tabIndex={0} className={`chip ${picked.includes(id) ? 'on' : ''}`}
                    onClick={() => setPicked(picked.includes(id) ? picked.filter((x) => x !== id) : picked.length < 3 ? [...picked, id] : picked)}><Bot size={12} /> {n}</span>
                ))}
              </div>
            )}
            <input className="input" placeholder="Why (optional, one sentence)" value={reason} onChange={(e) => setReason(e.target.value)} maxLength={300} />
            <div className="toolbar">
              <button className="btn primary tiny" disabled={important === null} onClick={save}>Save label</button>
              <button className="btn tiny" onClick={again}><RotateCw /> Ask Laya again</button>
              <span className="small muted">{fmtAgo(d.created_at ?? '')}</span>
            </div>
            {retry && <p className="small">{retry.text}</p>}
            {retry?.raw && <LayaProbs r={retry.raw} agentP={agentP} names={names} />}
            {err && <p className="small warn-line">{err}</p>}
          </div>
        </div>
      )}
    </li>
  )
}

export default function LayaAdmin() {
  const s = usePoll((sig) => api.laya(sig), [], 30000)
  const [queue, setQueue] = useState(true)
  const list = usePoll((sig) => api.layaDecisions(queue, sig), [queue])
  const ag = usePoll((sig) => api.agents(sig), [])
  const names = Object.fromEntries((ag.data?.items ?? []).filter((a) => a.enabled).map((a) => [a.id, a.name]))
  const d = s.data
  const setMode = async (m: LayaResp['status']['mode']) => { await api.setLayaMode(m); s.refresh() }
  const setNewsMode = async (m: LayaResp['news']['mode']) => { await api.setLayaNewsMode(m); s.refresh() }
  return (
    <>
      <div className="page-head">
        <div>
          <h1>Laya</h1>
          <p>The local model that triages changes. For each colleague and change story it reads a card (what the statistics found, how rare it is, the colleague's role, graphs and thumbs, what else changed, outages and news) and answers: send it to them or not, how important it is, and which specialist agents should explain it. Laya is <a href="https://huggingface.co/convaiinnovations/laya" target="_blank" rel="noreferrer">convaiinnovations/laya</a>, a decision model that answers with probabilities; its heads are fitted on Claude's labels first, then on colleagues' labels below and their thumbs on alerts. It also reads every new news item: is it about power, what about, when, where, how important, which data it could move, should the agents check the data, and who should be told (<Link to="/admin/pipeline?view=news">Pipeline → News</Link>).</p>
        </div>
      </div>
      <ErrorNote error={s.error} />
      {d && (
        <div className="grid side-right">
          <div className="stack">
            <Stats d={d} />
            <FitCard d={d} />
            {d.status.server && <NewsFitCard srv={d.status.server} roles={d.news.roles} />}
            <Card title={queue ? 'Label queue: decisions without a colleague\'s label' : 'Recent decisions'}
              right={<div className="seg"><button className={queue ? 'on' : ''} onClick={() => setQueue(true)}>To label</button><button className={!queue ? 'on' : ''} onClick={() => setQueue(false)}>All</button></div>}
              foot="Disagreements between Laya and the rules come first. Your label is the gold standard: Laya is judged on it and trained towards it.">
              <ErrorNote error={list.error} />
              {list.data && list.data.items.length === 0 && <div className="empty-state"><b>Nothing to label</b>Decisions appear when new changes reach colleagues' inboxes, or run <code>python -m app.ai.laya_label --build 30</code>.</div>}
              <ul className="list">{list.data?.items.map((x) => <LabelRow key={x.id} d={x} names={names} agentP={d.agent_p} onDone={() => { list.refresh(); s.refresh() }} />)}</ul>
            </Card>
          </div>
          <aside className="stack">
            <Card title="Mode">
              <div className="mode-list">
                {MODES.map((m) => (
                  <label key={m.id} className={`det-opt ${d.status.mode === m.id ? 'on' : ''}`}>
                    <input type="radio" name="laya-mode" checked={d.status.mode === m.id} onChange={() => setMode(m.id)} />
                    <span><b>{m.label}</b><small>{m.text}</small></span>
                  </label>
                ))}
              </div>
              <p className="small muted">Laya also sees stories up to {d.relax}× less rare than a colleague's setting, so it can let through what the rules would miss.</p>
            </Card>
            <Card title="News" foot={<><Link to="/admin/pipeline?view=news">Each item, step by step, on Pipeline → News</Link>. Checks started by news stop at their own daily cap.</>}>
              <div className="mode-list">
                {NEWS_MODES.map((m) => (
                  <label key={m.id} className={`det-opt ${d.news.mode === m.id ? 'on' : ''}`}>
                    <input type="radio" name="laya-news-mode" checked={d.news.mode === m.id} onChange={() => setNewsMode(m.id)} />
                    <span><b>{m.label}</b><small>{m.text}</small></span>
                  </label>
                ))}
              </div>
              <p className="small">Last 24 hours: <b>{d.news.decided}</b> classified, <b>{d.news.power}</b> about power, <b>{d.news.inspect}</b> sent to the agents to check the data, <b>{d.news.alerts}</b> news alerts.</p>
              {!d.news.enabled && d.news.mode !== 'off' && <p className="small warn-line">Needs <code>LAYA_API=laya</code> and Laya's server.</p>}
            </Card>
            <Card title="Server">
              <ul className="small tight">
                <li>Model: <b>{d.status.model ?? 'none'}</b> {d.status.reachable === true ? <Badge kind="good">Reachable</Badge> : d.status.reachable === false ? <Badge kind="critical">Not reachable</Badge> : null}</li>
                <li className="mono">{d.status.url ?? 'LAYA_URL not set'}</li>
                {d.status.api === 'laya'
                  ? <>
                      {d.status.server && <li>Engine {d.status.server.engine} (convaiinnovations/laya)</li>}
                      <li>A specialist is sent when Laya is at least {pct(d.agent_p)} sure (<code>LAYA_AGENT_P</code>)</li>
                      {d.status.reachable === false && <li className="muted">Start it on this Mac: <code>training/laya/.venv/bin/python training/laya/serve_laya.py</code></li>}
                    </>
                  : <li>Prompt {d.status.prompt_version}</li>}
              </ul>
              {d.status.api === 'laya'
                ? d.status.server && (
                    <details><summary className="small">The {Object.keys(d.status.server.questions).length} questions it answers</summary>
                      <ul className="small tight q-list">
                        {Object.entries(d.status.server.questions).map(([id, q]) => (
                          <li key={id}><b>{id.startsWith('agent_') ? (names[id.slice(6)] ?? id.slice(6)) : id}</b>: {q.instructions.replace(/^.*?(Should this specialist look at it\?)\s*/, '')}
                            <span className="muted"> ({Array.isArray(q.criteria) ? q.criteria.join(' · ') : Object.keys(q.criteria).join(' / ')})</span></li>
                        ))}
                      </ul>
                    </details>)
                : <details><summary className="small">System prompt</summary><pre className="card-text">{d.system_prompt}</pre></details>}
            </Card>
            <Card title="Investigations, last 7 days" foot={`Automatic ones stop at ${d.per_day} a day${d.auto ? '' : ' (automatic investigations are off)'}; "Investigate" in the inbox always works.`}>
              <ul className="small tight">
                {d.investigations.length === 0 && <li className="muted">None yet</li>}
                {d.investigations.map((r) => <li key={`${r.status}${r.trigger}`}>{r.n} {r.status} ({r.trigger})</li>)}
              </ul>
            </Card>
            <Card title="Training Laya">
              <ol className="small tight">
                <li>Cards for recent stories: <code>python -m app.ai.laya_label --build 30</code></li>
                <li>Claude labels them (needs <code>ANTHROPIC_API_KEY</code>; <code>--dry-run</code> shows the cost first).</li>
                <li>Colleagues label here; thumbs on alerts count as personal labels.</li>
                <li><code>training/get_data.sh</code> downloads the labelled cards; <code>training/laya/fit_laya.py</code> fits Laya's heads (convaiinnovations/laya) on them and scores them against the rules.</li>
                <li>News: labelled items (<code>news_laya_labels</code>) are exported with <code>python -m app.ai.news_laya --export</code> and <code>--questions</code> into <code>training/data/</code>; the same fit run fits the news questions.</li>
                <li>Serve it on this Mac (<code>training/laya/serve_laya.py</code>, port 8765); the app finds it with <code>LAYA_API=laya</code>.</li>
              </ol>
            </Card>
          </aside>
        </div>
      )}
    </>
  )
}
