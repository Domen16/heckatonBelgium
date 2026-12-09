import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Link, useLocation, useNavigate, useParams } from 'react-router-dom'
import {
  AlertTriangle, ArrowUp, BarChart3, Check, CheckCircle2, ChevronRight, CircleDashed, Copy, ExternalLink, GitBranch, LineChart,
  MoreHorizontal, PanelLeft, Pencil, Pin, PinOff, ScatterChart, Search, Sparkles, Square, SquarePen, ThumbsDown, ThumbsUp, Trash2, X,
} from 'lucide-react'
import { api, chatStream, type ChatResp, type ChatSource, type ChatStep, type Conversation } from '../api'
import { Logo } from '../components/brand'
import { CiteContext } from '../components/chat/Cite'
import Markdown from '../components/chat/Markdown'
import { fmtDate } from '../format'
import { usePoll } from '../hooks'
import { tracked, useProfile } from '../profile'

type Live = { steps: ChatStep[]; model: string | null; error: string | null; started: number }
type Turn = { key: string; question: string; resp?: ChatResp; live?: Live; votes?: number | null }

/* ------------------------------------------------------------------ steps in words */
const spanText = (a?: unknown, b?: unknown) => {
  const f = (v: unknown) => (typeof v === 'string' && v ? fmtDate(v.length === 10 ? v + 'T12:00:00Z' : v.replace(' ', 'T')) : null)
  const x = f(a)
  const y = f(b)
  return x && y ? (x === y ? ` · ${x}` : ` · ${x} to ${y}`) : x ? ` · from ${x}` : ''
}
function stepText(s: ChatStep, name: (id: string) => string): string {
  const a = s.args as Record<string, unknown>
  const ids = (v: unknown) => (Array.isArray(v) ? v.slice(0, 3).map((x) => name(String(x))).join(', ') + (v.length > 3 ? ` and ${v.length - 3} more` : '') : '')
  switch (s.tool) {
    case 'list_series': return a.query ? `Looking up data on “${a.query}”` : 'Looking up the available data'
    case 'get_latest': return `Reading the latest ${ids(a.series_ids)}`
    case 'series_stats': return `Analysing ${ids(a.series_ids)}${spanText(a.start, a.end)}`
    case 'find_events': return `Checking anomaly events${a.rule ? ` (${a.rule})` : ''}${spanText(a.start, a.end)}`
    case 'event_briefing': return `Reading the briefing of event ${a.event_id}`
    case 'search_news': return `Searching the news${a.query ? ` for “${a.query}”` : ''}${a.for_me ? ', ranked for you' : ''}${spanText(a.start, a.end)}`
    case 'my_alerts': return 'Checking your alerts'
    case 'make_chart': return `Drawing a ${a.kind === 'profile' ? 'daily-profile' : String(a.kind ?? '')} chart${a.title ? `: ${a.title}` : ''}`
    default: return s.tool
  }
}

/* ------------------------------------------------------------------ conversation list */
function groupOf(iso: string, now = new Date()): string {
  const d = new Date(iso)
  const day = (x: Date) => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime()
  const diff = (day(now) - day(d)) / 86400000
  return diff < 1 ? 'Today' : diff < 2 ? 'Yesterday' : diff < 7 ? 'Previous 7 days' : diff < 30 ? 'Previous 30 days' : 'Older'
}

function ConvRow({ c, active, profileId, onChanged, onDeleted }: {
  c: Conversation; active: boolean; profileId: string; onChanged: () => void; onDeleted: () => void
}) {
  const [menu, setMenu] = useState(false)
  const [edit, setEdit] = useState<string | null>(null)
  useEffect(() => {
    if (!menu) return
    const close = () => setMenu(false)
    window.addEventListener('click', close)
    return () => window.removeEventListener('click', close)
  }, [menu])
  const rename = async () => {
    if (edit && edit.trim() && edit.trim() !== c.title) { await api.updateConversation(profileId, c.id, { title: edit.trim() }); onChanged() }
    setEdit(null)
  }
  return (
    <div className={`conv ${active ? 'active' : ''}`}>
      {edit !== null ? (
        <input autoFocus value={edit} maxLength={120} onChange={(e) => setEdit(e.target.value)} onBlur={rename}
          onKeyDown={(e) => { if (e.key === 'Enter') rename(); if (e.key === 'Escape') setEdit(null) }} aria-label="Conversation title" />
      ) : (
        <Link to={`/ask/${c.id}`} title={c.title}>{c.title}</Link>
      )}
      {c.pinned && edit === null && <Pin className="pin" />}
      <button className={`icon-btn ${menu ? 'on' : ''}`} aria-label="Conversation options" onClick={(e) => { e.stopPropagation(); setMenu((m) => !m) }}><MoreHorizontal /></button>
      {menu && (
        <div className="conv-menu" role="menu" onClick={(e) => e.stopPropagation()}>
          <button role="menuitem" onClick={() => { setMenu(false); setEdit(c.title) }}><Pencil /> Rename</button>
          <button role="menuitem" onClick={async () => { setMenu(false); await api.updateConversation(profileId, c.id, { pinned: !c.pinned }); onChanged() }}>
            {c.pinned ? <><PinOff /> Unpin</> : <><Pin /> Pin to top</>}
          </button>
          <button role="menuitem" className="danger" onClick={async () => {
            setMenu(false)
            if (!window.confirm(`Delete “${c.title}”? This cannot be undone.`)) return
            await api.deleteConversation(profileId, c.id)
            onDeleted()
          }}><Trash2 /> Delete</button>
        </div>
      )}
    </div>
  )
}

function Conversations({ items, activeId, profileId, refresh, onNew }: {
  items: Conversation[]; activeId: string | null; profileId: string | null; refresh: () => void; onNew: () => void
}) {
  const nav = useNavigate()
  const [q, setQ] = useState('')
  const shown = items.filter((c) => !q || c.title.toLowerCase().includes(q.toLowerCase()))
  const groups: [string, Conversation[]][] = []
  for (const c of shown) {
    const g = c.pinned ? 'Pinned' : groupOf(c.updated_at)
    const last = groups[groups.length - 1]
    if (last && last[0] === g) last[1].push(c)
    else groups.push([g, [c]])
  }
  return (
    <aside className="convs" aria-label="Conversations">
      <div className="convs-head">
        <button className="btn" onClick={onNew}><SquarePen /> New chat</button>
      </div>
      {profileId ? (
        <>
          {items.length > 6 && (
            <label className="convs-search"><Search /><input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search chats" /></label>
          )}
          <div className="convs-list">
            {items.length === 0 && <div className="small faint" style={{ padding: '10px 10px' }}>Your conversations will appear here.</div>}
            {groups.map(([g, cs]) => (
              <div key={g}>
                <div className="convs-group">{g}</div>
                {cs.map((c) => (
                  <ConvRow key={c.id} c={c} active={c.id === activeId} profileId={profileId} onChanged={refresh}
                    onDeleted={() => { refresh(); if (c.id === activeId) nav('/ask') }} />
                ))}
              </div>
            ))}
          </div>
        </>
      ) : (
        <div className="small muted" style={{ padding: '6px 14px' }}>
          Chats are kept per profile. <Link to="/welcome">Set up your profile</Link> to keep them and get answers for your work.
        </div>
      )}
    </aside>
  )
}

/* ------------------------------------------------------------------ one answer */
function Sources({ sources, flashN }: { sources: ChatSource[]; flashN: number | null }) {
  if (!sources.length) return null
  return (
    <div className="sources-row" aria-label="Sources">
      {sources.map((s) => {
        const internal = s.url?.startsWith('/')
        const body = <><span className="n">{s.n}</span><span className="tt">{s.title}</span>{s.url && !internal && <ExternalLink />}</>
        const cls = `src-chip ${flashN === s.n ? 'flash' : ''}`
        const title = [s.title, s.publisher, s.date].filter(Boolean).join(' · ')
        if (!s.url) return <span key={s.n} id={`src-${s.n}`} className={cls} title={title}>{body}</span>
        return internal
          ? <Link key={s.n} id={`src-${s.n}`} className={cls} to={s.url} title={title}>{body}</Link>
          : <a key={s.n} id={`src-${s.n}`} className={cls} href={s.url} target="_blank" rel="noreferrer noopener" title={title}>{body}</a>
      })}
    </div>
  )
}

function plain(answer: string): string {
  return answer.replace(/\[\[chart:\d+\]\]\n?/g, '').replace(/\[(\d{1,3})\]/g, '').replace(/[ \t]+\n/g, '\n').trim()
}

function Answer({ t, name }: { t: Turn; name: (id: string) => string }) {
  const r = t.resp!
  const [vote, setVote] = useState<number>(t.votes ?? 0)
  const [copied, setCopied] = useState(false)
  const [flashN, setFlashN] = useState<number | null>(null)
  const ctx = useMemo(() => ({
    sources: new Map(r.sources.map((s) => [s.n, s])),
    flash: (n: number) => {
      setFlashN(n)
      document.getElementById(`src-${n}`)?.scrollIntoView({ behavior: 'smooth', block: 'nearest' })
      window.setTimeout(() => setFlashN(null), 1600)
    },
  }), [r.sources])
  const rate = async (v: 1 | -1) => {
    if (!r.id || vote === v) return
    setVote(v)
    await api.feedback('chat', r.id, v)
  }
  const uncited = r.checks?.sentences_with_numbers_without_source ?? []
  return (
    <CiteContext.Provider value={ctx}>
      <div className={t.live === undefined && t.key.startsWith('live') ? 'answer-in' : ''}>
        {r.error && !r.answer && <div className="notice"><AlertTriangle size={14} style={{ verticalAlign: -2 }} /> {r.error}</div>}
        {r.answer && <Markdown text={r.answer} charts={r.charts ?? []} />}
        <Sources sources={r.sources} flashN={flashN} />
        {r.answer && (
          <div className="answer-tools">
            <button className="icon-btn" title="Copy answer" onClick={async () => { await navigator.clipboard.writeText(plain(r.answer!)); setCopied(true); window.setTimeout(() => setCopied(false), 1400) }}>
              {copied ? <Check /> : <Copy />}
            </button>
            <button className={`icon-btn ${vote === 1 ? 'on' : ''}`} title="Useful" aria-pressed={vote === 1} onClick={() => rate(1)}><ThumbsUp /></button>
            <button className={`icon-btn ${vote === -1 ? 'on' : ''}`} title="Not useful" aria-pressed={vote === -1} onClick={() => rate(-1)}><ThumbsDown /></button>
            <span className="sep" />
            {r.checks?.ok
              ? <span className="info ok" title="Every sentence with a figure cites a tool result"><CheckCircle2 /> All figures sourced</span>
              : r.checks && <span className="info" title="Sentences with numbers but no citation; check them against the sources"><AlertTriangle /> {uncited.length} {uncited.length === 1 ? 'sentence' : 'sentences'} without a source</span>}
            <span className="info">{(r.ms / 1000).toFixed(1)} s{r.model ? ` · ${r.model}` : ''}</span>
          </div>
        )}
        {r.steps.length > 0 && (
          <details className="how">
            <summary><ChevronRight /> How I got this · {r.steps.length} {r.steps.length === 1 ? 'step' : 'steps'}</summary>
            <ol>{r.steps.map((s, i) => <li key={i}>{stepText(s, name)} <span className="faint">· {s.ok ? s.summary : `failed: ${s.summary}`} · {s.ms} ms</span></li>)}</ol>
            {uncited.length > 0 && <div className="warn">Without a source: {uncited.map((u) => `“${u}”`).join(' ')}</div>}
          </details>
        )}
      </div>
    </CiteContext.Provider>
  )
}

function Working({ live, name }: { live: Live; name: (id: string) => string }) {
  const [now, setNow] = useState(Date.now())
  useEffect(() => { const t = window.setInterval(() => setNow(Date.now()), 500); return () => window.clearInterval(t) }, [])
  const secs = Math.max(0, Math.round((now - live.started) / 1000))
  if (live.error) return <div className="notice"><AlertTriangle size={14} style={{ verticalAlign: -2 }} /> {live.error}</div>
  return (
    <div className="working" aria-live="polite">
      {live.steps.map((s, i) => (
        <div key={i} className={`line ${s.ok ? 'done' : 'fail'}`}>{s.ok ? <CheckCircle2 /> : <AlertTriangle />}<span>{stepText(s, name)}</span><span className="ms">{s.ok ? s.summary : 'retrying'}</span></div>
      ))}
      <div className="line"><span className="spinner" /><span className="shimmer-text">{live.steps.length === 0 ? 'Thinking' : live.steps.some((s) => s.tool === 'make_chart') ? 'Writing the answer' : 'Working'}… {secs > 3 ? `${secs} s` : ''}</span></div>
    </div>
  )
}

/* ------------------------------------------------------------------ empty state */
function Starters({ onPick }: { onPick: (q: string) => void }) {
  const { profile } = useProfile()
  const series = usePoll((s) => api.series(s), [])
  const mine = tracked(profile, 'series')
  const nameOf = (id: string) => series.data?.series.find((x) => x.id === id)?.name ?? profile?.items.find((i) => i.key === id)?.label ?? id
  const first = mine[0] ?? 'be.imbalance.price'
  const w = profile?.watches.find((x) => x.enabled && !x.minus_series)
  const items = [
    { icon: Sparkles, title: profile ? 'Catch up' : 'Today in the market', q: profile ? 'What did I miss since yesterday? Start with what matters most for my work.' : 'What happened in the Belgian power market today?' },
    { icon: LineChart, title: 'Plot a trend', q: `Plot ${nameOf(first).toLowerCase()} over the last 7 days${w && w.series_id === first ? ' with my alert level' : ''} and summarise it.` },
    { icon: ScatterChart, title: 'Find a relation', q: 'How does the imbalance price relate to the system imbalance over the last 30 days? Show a scatter.' },
    { icon: BarChart3, title: 'Count and compare', q: w ? `How many hours per day was ${nameOf(w.series_id).toLowerCase()} beyond my level this month? Show a bar chart.` : 'How many hours per day were Belgian day-ahead prices negative in the last 30 days? Show a bar chart.' },
    { icon: GitBranch, title: 'Explain a process', q: 'Explain how the Belgian imbalance price is set, as a flowchart.' },
    { icon: CircleDashed, title: 'A typical day', q: 'Show the average daily profile of solar and wind over the last 30 days.' },
  ]
  return (
    <div className="chat-empty">
      <div className="mark"><Logo /></div>
      <h1>{profile ? 'What would you like to know?' : 'Ask about the Belgian power market'}</h1>
      <p>Answers come from live data and news, with a source for every figure. Ask for charts, comparisons, tables or a flowchart.</p>
      <div className="starters">
        {items.map((s) => (
          <button key={s.title} className="starter" onClick={() => onPick(s.q)}>
            <s.icon /><div><b>{s.title}</b><span>{s.q}</span></div>
          </button>
        ))}
      </div>
    </div>
  )
}

/* ------------------------------------------------------------------ page */
export default function Ask() {
  const { id: routeId } = useParams()
  const loc = useLocation()
  const nav = useNavigate()
  const { id: profileId } = useProfile()
  const convs = usePoll((s) => (profileId ? api.conversations(profileId, s) : Promise.resolve({ items: [] as Conversation[] })), [profileId])
  const series = usePoll((s) => api.series(s), [])
  const name = useCallback((id: string) => series.data?.series.find((x) => x.id === id)?.name ?? id, [series.data])

  const [turns, setTurns] = useState<Turn[]>([])
  const [title, setTitle] = useState<string | null>(null)
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const [loadError, setLoadError] = useState<string | null>(null)
  const [collapsed, setCollapsed] = useState(() => localStorage.getItem('chat-list') === 'hidden')
  const [mobileList, setMobileList] = useState(false)
  const [scrolled, setScrolled] = useState(false)
  const current = useRef<string | null>(routeId ?? null)
  const abort = useRef<AbortController | null>(null)
  const scroller = useRef<HTMLDivElement>(null)
  const box = useRef<HTMLTextAreaElement>(null)

  const toBottom = (smooth = true) => window.requestAnimationFrame(() => {
    const el = scroller.current
    if (el) el.scrollTo({ top: el.scrollHeight, behavior: smooth ? 'smooth' : 'auto' })
  })
  const nearBottom = () => { const el = scroller.current; return !el || el.scrollHeight - el.scrollTop - el.clientHeight < 160 }

  // Open a conversation from the list (not the one this page just created while answering).
  useEffect(() => {
    setMobileList(false)
    if (!routeId) {
      if (current.current !== null) { abort.current?.abort(); setBusy(false) }
      current.current = null
      setTurns([]); setTitle(null); setLoadError(null)
      return
    }
    if (routeId === current.current && turns.length) return
    abort.current?.abort(); setBusy(false)
    current.current = routeId
    setTurns([]); setLoadError(null)
    if (!profileId) return
    const ctrl = new AbortController()
    api.conversation(profileId, routeId, ctrl.signal).then((c) => {
      setTitle(c.title)
      setTurns(c.turns.map((t) => ({ key: String(t.id), question: t.question, resp: { ...t, charts: t.charts ?? [], sources: t.sources ?? [], steps: t.steps ?? [] }, votes: t.votes })))
      toBottom(false)
    }).catch((e) => { if (!ctrl.signal.aborted) setLoadError(e instanceof Error ? e.message : String(e)) })
    return () => ctrl.abort()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [routeId, profileId])

  const send = useCallback(async (question: string) => {
    const q = question.trim()
    if (!q || busy) return
    const key = `live-${Date.now()}`
    const patch = (f: (t: Turn) => Turn) => setTurns((ts) => ts.map((t) => (t.key === key ? f(t) : t)))
    setTurns((ts) => [...ts, { key, question: q, live: { steps: [], model: null, error: null, started: Date.now() } }])
    setText('')
    setBusy(true)
    toBottom()
    const ctrl = new AbortController()
    abort.current = ctrl
    try {
      await chatStream({ question: q, profileId, conversationId: current.current }, (ev) => {
        if (ev.type === 'start') {
          if (ev.conversation_id && ev.conversation_id !== current.current) {
            current.current = ev.conversation_id
            setTitle(ev.title)
            nav(`/ask/${ev.conversation_id}`, { replace: true })
            convs.refresh()
          }
        } else if (ev.type === 'step') {
          // '_model' marks a (re)start on a model: a fallback model starts the tool calls again.
          if (ev.tool === '_model') patch((t) => ({ ...t, live: { ...t.live!, steps: [], model: String(ev.args.model ?? '') } }))
          else patch((t) => ({ ...t, live: { ...t.live!, steps: [...t.live!.steps, ev] } }))
          if (nearBottom()) toBottom()
        } else if (ev.type === 'done') {
          patch((t) => ({ ...t, resp: ev.result, live: undefined }))
          if (nearBottom()) toBottom()
        } else if (ev.type === 'error') {
          patch((t) => ({ ...t, live: { ...t.live!, error: ev.error } }))
        }
      }, ctrl.signal)
    } catch (e) {
      if (!ctrl.signal.aborted) patch((t) => ({ ...t, live: { ...t.live!, error: e instanceof Error ? e.message : String(e) } }))
      else patch((t) => (t.live ? { ...t, live: { ...t.live, error: 'Stopped. The answer is still saved in this conversation when it completes.' } } : t))
    } finally {
      setBusy(false)
      convs.refresh()
      box.current?.focus()
    }
  }, [busy, profileId, nav, convs])

  // A question handed over from the dashboard.
  useEffect(() => {
    const q = (loc.state as { q?: string } | null)?.q
    if (q) {
      nav(loc.pathname, { replace: true, state: null })
      send(q)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  // Auto-grow the composer.
  useEffect(() => {
    const el = box.current
    if (!el) return
    el.style.height = 'auto'
    el.style.height = Math.min(el.scrollHeight, 220) + 'px'
  }, [text])

  const newChat = () => { nav('/ask'); window.setTimeout(() => box.current?.focus(), 0) }
  const toggleList = () => {
    if (window.matchMedia('(max-width: 900px)').matches) { setMobileList((v) => !v); return }
    setCollapsed((c) => { localStorage.setItem('chat-list', c ? 'shown' : 'hidden'); return !c })
  }
  const shownTitle = title ?? convs.data?.items.find((c) => c.id === routeId)?.title ?? (turns[0]?.question ?? 'New chat')

  return (
    <div className={`chat-shell ${collapsed ? 'collapsed' : ''} ${mobileList ? 'show-convs' : ''}`}>
      <Conversations items={convs.data?.items ?? []} activeId={routeId ?? null} profileId={profileId} refresh={convs.refresh} onNew={newChat} />
      <section className="thread">
        <div className={`thread-head ${scrolled ? 'scrolled' : ''}`}>
          <button className="icon-btn" onClick={toggleList} title={collapsed ? 'Show chats' : 'Hide chats'} aria-label="Toggle chat list">{mobileList ? <X /> : <PanelLeft />}</button>
          <span className="title">{turns.length ? shownTitle : ''}</span>
          {turns.length > 0 && <button className="icon-btn" onClick={newChat} title="New chat" aria-label="New chat"><SquarePen /></button>}
        </div>
        <div className="thread-scroll" ref={scroller} onScroll={(e) => setScrolled(e.currentTarget.scrollTop > 4)}>
          {turns.length === 0 && !routeId && <Starters onPick={(q) => send(q)} />}
          {loadError && <div className="thread-inner"><div className="notice error-text">Could not open this chat: {loadError}</div></div>}
          {turns.length > 0 && (
            <div className="thread-inner">
              {turns.map((t) => (
                <div className="turn" key={t.key}>
                  <div className="q"><div className="bubble">{t.question}</div></div>
                  <div className="a">
                    <div className="who" aria-hidden><Logo /></div>
                    <div className="body">
                      {t.live ? <Working live={t.live} name={name} /> : t.resp ? <Answer t={t} name={name} /> : null}
                    </div>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
        <div className="composer-wrap">
          <form className="composer" onSubmit={(e) => { e.preventDefault(); send(text) }}>
            <textarea ref={box} rows={1} value={text} autoFocus maxLength={4000}
              placeholder={turns.length ? 'Ask a follow-up…' : 'Ask about prices, balancing, renewables or the news…'}
              onChange={(e) => setText(e.target.value)}
              onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); send(text) } }} />
            {busy
              ? <button type="button" className="send-btn" title="Stop" aria-label="Stop" onClick={() => abort.current?.abort()}><Square fill="currentColor" /></button>
              : <button type="submit" className="send-btn" disabled={!text.trim()} title="Send" aria-label="Send"><ArrowUp /></button>}
          </form>
          <div className="composer-note">Answers use public data and news only, and cite a source for every figure. Check important numbers in the sources.</div>
        </div>
      </section>
    </div>
  )
}
