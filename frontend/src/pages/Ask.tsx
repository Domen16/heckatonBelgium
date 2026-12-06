import { useEffect, useRef, useState } from 'react'
import { api, type ChatResp } from '../api'
import { Cited, SourceList, Thumbs } from '../components/ai'
import { Badge, ErrorNote } from '../components/ui'
import { fmtAgo } from '../format'
import { usePoll } from '../hooks'
import { useProfileId } from '../profile'
import { Link } from 'react-router-dom'

type Msg = { role: 'user' | 'assistant'; content: string; resp?: ChatResp }

const PERSONAL = [
  'What did I miss since yesterday that matters for my work?',
  'Which news this week fits my setup best, and why?',
]
const SUGGESTED = [
  'What happened in the Belgian market this week that matters for balancing?',
  'Prices spiked on Thursday evening. What happened, and has this happened before?',
  'How often was the Belgian day-ahead price negative in the last 90 days?',
  'Which news in the last 7 days matters for storage or flexibility?',
  'Compare Belgian and Dutch day-ahead prices this week.',
]

function Answer({ m, idx }: { m: Msg; idx: number }) {
  const r = m.resp!
  if (r.error) return <div className="notice error-text">{r.error}</div>
  const valid = new Set(r.sources.map((s) => s.n))
  return (
    <div>
      <div className="answer">
        {(r.answer ?? '').split(/\n+/).map((para, i) => (
          <p key={i}><Cited text={para} href={(id) => (valid.has(Number(id)) ? `#src-${idx}-${id}` : undefined)} /></p>
        ))}
      </div>
      {r.sources.length > 0 && (
        <SourceList sources={r.sources} idPrefix={`src-${idx}-`} />
      )}
      <div className="row small" style={{ flexWrap: 'wrap', marginTop: 6 }}>
        {r.checks?.ok ? <Badge kind="good">All figures sourced</Badge>
          : r.checks ? <Badge kind="warning" title={r.checks.sentences_with_numbers_without_source.join('\n')}>
            {r.checks.sentences_with_numbers_without_source.length} sentence(s) with figures but no source
            {r.checks.unknown_markers_removed.length ? `; ${r.checks.unknown_markers_removed.length} bad citation(s) removed` : ''}</Badge> : null}
        <span className="muted">{r.model} · {(r.ms / 1000).toFixed(1)} s · {r.steps.length} tool call{r.steps.length === 1 ? '' : 's'}</span>
      </div>
      {r.steps.length > 0 && (
        <details className="small" style={{ marginTop: 4 }}>
          <summary>How I got this</summary>
          <ol>
            {r.steps.map((s, i) => (
              <li key={i}><span className="mono">{s.tool}</span>({Object.entries(s.args).map(([k, v]) => `${k}=${JSON.stringify(v)}`).join(', ')}) → {s.summary}, {s.ms} ms</li>
            ))}
          </ol>
        </details>
      )}
      <div style={{ marginTop: 6 }}><Thumbs upLabel="Useful" downLabel="Wrong or not useful" onVote={(v) => api.feedback('chat', r.id, v)} /></div>
    </div>
  )
}

export default function Ask() {
  const status = usePoll((s) => api.aiStatus(s), [])
  const logs = usePoll((s) => api.chatLogs(s), [], 60000)
  const [msgs, setMsgs] = useState<Msg[]>([])
  const [input, setInput] = useState('')
  const [role, setRole] = useState(() => localStorage.getItem('role') ?? '')
  const profileId = useProfileId()
  const prof = usePoll((s) => (profileId ? api.profile(profileId, s) : Promise.resolve(null)), [profileId])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const end = useRef<HTMLDivElement>(null)

  useEffect(() => { localStorage.setItem('role', role) }, [role])
  useEffect(() => { end.current?.scrollIntoView({ behavior: 'smooth', block: 'end' }) }, [msgs, busy])

  const send = async (text: string) => {
    const q = text.trim()
    if (!q || busy) return
    const next: Msg[] = [...msgs, { role: 'user', content: q }]
    setMsgs(next)
    setInput('')
    setBusy(true)
    setError(null)
    try {
      const r = await api.chat(next.map(({ role, content }) => ({ role, content })), role, profileId)
      setMsgs([...next, { role: 'assistant', content: r.answer ?? '', resp: r }])
      logs.refresh()
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy(false)
    }
  }

  const llm = status.data?.llm
  return (
    <>
      <div className="page-head">
        <div>
          <h1>Ask</h1>
          <p>Ask your own market question. The assistant looks things up in the collected data, events and news with read-only tools, and every figure links to its source and date.</p>
        </div>
        {profileId ? (
          <div className="small">Answers use your setup: <b>{prof.data?.label ?? '…'}</b> · <Link to="/me">change</Link></div>
        ) : (
          <div className="row small">
            <label className="muted" htmlFor="role">My focus</label>
            <select id="role" className="input" value={role} onChange={(e) => setRole(e.target.value)}>
              <option value="">All products</option>
              {Object.entries(status.data?.roles ?? {}).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </select>
            <Link to="/me">Set up my profile</Link>
          </div>
        )}
      </div>
      {status.data && !llm?.provider && (
        <div className="notice" style={{ marginBottom: 12 }}>
          Chat needs an LLM. Put <code>GEMINI_API_KEY</code> (from a Google Cloud project with billing enabled) or <code>ANTHROPIC_API_KEY</code> in <code>.env</code> and run <code>docker compose up -d</code>. Everything else works without it.
        </div>
      )}
      <div className="grid side-right">
        <div className="card chat">
          {msgs.length === 0 && (
            <div className="stack" style={{ gap: 8 }}>
              <div className="small muted">Try one of these:</div>
              <div className="row" style={{ flexWrap: 'wrap', gap: 8 }}>
                {[...(profileId ? PERSONAL : []), ...SUGGESTED].map((q) => <button key={q} className="chip" onClick={() => send(q)} disabled={!llm?.provider}>{q}</button>)}
              </div>
            </div>
          )}
          {msgs.map((m, i) => (
            <div key={i} className={`msg ${m.role}`}>
              {m.role === 'user' ? <div className="bubble">{m.content}</div> : <Answer m={m} idx={i} />}
            </div>
          ))}
          {busy && <div className="msg assistant muted small">Looking it up…</div>}
          <ErrorNote error={error} />
          <div ref={end} />
          <form className="composer" onSubmit={(e) => { e.preventDefault(); send(input) }}>
            <textarea className="input" rows={2} value={input} placeholder="Ask about prices, imbalance, events or news…"
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send(input) } }} />
            <button className="btn primary" type="submit" disabled={busy || !input.trim() || !llm?.provider}>Ask</button>
          </form>
          {msgs.length > 0 && <button className="btn tiny" style={{ marginTop: 8 }} onClick={() => setMsgs([])}>New conversation</button>}
        </div>
        <aside className="card">
          <h3 style={{ marginBottom: 8 }}>Recent questions</h3>
          {llm?.provider && <div className="small muted" style={{ marginBottom: 8 }}>Model: {llm.model}</div>}
          <ul className="list small">
            {(logs.data?.items ?? []).map((l) => (
              <li key={l.id}>
                <a href="#" onClick={(e) => { e.preventDefault(); setInput(l.question) }}>{l.question}</a>
                <div className="meta">{fmtAgo(l.created_at)}{l.error ? ' · failed' : ` · ${(l.ms / 1000).toFixed(1)} s`}{l.votes ? ` · ${l.votes > 0 ? '👍' : '👎'}` : ''}</div>
              </li>
            ))}
            {logs.data?.items.length === 0 && <li className="muted">None yet.</li>}
          </ul>
        </aside>
      </div>
    </>
  )
}
