import { useEffect, useState } from 'react'
import { api, type NewsItem } from '../api'
import { LabelChips, Thumbs } from '../components/ai'
import { Card, ErrorNote } from '../components/ui'
import { fmtAgo, fmtDayTime, fmtNum } from '../format'
import { usePoll } from '../hooks'
import { useProfileId } from '../profile'
import { Link } from 'react-router-dom'
import type { RankedNews } from '../api'

const SCOPES = [
  { key: 'energy', label: 'Energy press' },
  { key: 'regulator', label: 'EU institutions' },
  { key: 'tso', label: 'Elia' },
  { key: 'general', label: 'General news' },
]

// "New since your last visit" (novelty control): items fetched after the previous visit to this page.
const LAST_SEEN = (() => {
  const prev = Number(localStorage.getItem('news-last-seen') ?? 0)
  localStorage.setItem('news-last-seen', String(Date.now()))
  return prev
})()

function Row({ n, role }: { n: NewsItem | RankedNews; role: string }) {
  const why = 'why' in n ? n.why : null
  const isNew = LAST_SEEN > 0 && n.fetched_at && new Date(n.fetched_at).getTime() > LAST_SEEN
  return (
    <li>
      {isNew && <span className="tag new">New</span>}{' '}
      {n.url ? <a className="title" href={n.url} target="_blank" rel="noreferrer noopener">{n.title}</a> : <span className="title">{n.title}</span>}
      <div className="meta">
        <span>{n.source}</span>
        <span>· {n.published_at ? fmtDayTime(n.published_at) : 'no date'}</span>
        {n.language && <span>· {n.language.toUpperCase()}</span>}
        {n.companies && n.companies.length > 0 && <span>· {n.companies.join(', ')}</span>}
      </div>
      <div className="row" style={{ gap: 6, marginTop: 4, flexWrap: 'wrap' }}>
        <LabelChips n={n} />
        <Thumbs onVote={(r) => api.feedback('news', n.id, r, undefined, role)} />
      </div>
      {why && why.length > 0 && <div className="meta"><span>For you: {why.join(' · ')}</span></div>}
      {'also' in n && n.also && n.also.length > 0 && (
        <div className="meta"><span>Same story: {n.also.map((x, i) => <span key={x.id}>{i > 0 ? ', ' : ''}{x.url ? <a href={x.url} target="_blank" rel="noreferrer noopener">{(x.language ?? x.source).toUpperCase()}</a> : x.source}</span>)}</span></div>
      )}
      {n.summary && <div className="summary">{n.summary}</div>}
    </li>
  )
}

export default function News() {
  const [scopes, setScopes] = useState<string[]>(['energy', 'regulator', 'tso'])
  const [source, setSource] = useState('')
  const [q, setQ] = useState('')
  const [role, setRole] = useState(() => localStorage.getItem('role') ?? '')
  const [important, setImportant] = useState(false)
  const profileId = useProfileId()
  const [forMe, setForMe] = useState(true)
  const ranked = usePoll((s) => (profileId && forMe ? api.profileNews(profileId, 14, s) : Promise.resolve(null)), [profileId, forMe], 300000)
  const status = usePoll((s) => api.aiStatus(s), [])
  const [qDebounced, setQDebounced] = useState('')
  const [more, setMore] = useState<NewsItem[]>([])
  const [nextBefore, setNextBefore] = useState<string | null>(null)

  useEffect(() => {
    const t = window.setTimeout(() => setQDebounced(q), 300)
    return () => window.clearTimeout(t)
  }, [q])

  useEffect(() => { localStorage.setItem('role', role) }, [role])
  const params = { limit: 50, scope: scopes.join(',') || undefined, source: source || undefined, q: qDebounced || undefined,
    role: role || undefined, min_importance: important ? 'medium' : undefined }
  const news = usePoll((s) => api.news(params, s), [scopes.join(','), source, qDebounced, role, important], 120000)
  const sources = usePoll((s) => api.newsSources(s), [], 300000)

  useEffect(() => {
    setMore([])
    setNextBefore(news.data?.next_before ?? null)
  }, [news.data])

  const loadMore = async () => {
    if (!nextBefore) return
    const r = await api.news({ ...params, before: nextBefore })
    setMore((m) => [...m, ...r.items])
    setNextBefore(r.next_before)
  }

  const toggle = (k: string) => setScopes((s) => (s.includes(k) ? s.filter((x) => x !== k) : [...s, k]))
  const items = [...(news.data?.items ?? []), ...more]

  return (
    <>
      <div className="page-head">
        <div>
          <h1>News</h1>
          <p>Items from open RSS/Atom feeds and Elia's open-data announcements, polled every 15 minutes. Each item is labelled for importance and product (by a colleague, Claude or the local model, in that order of trust). Pick your focus to see only what matters for your products; Your “relevant” and “not relevant” votes teach the classifier.</p>
        </div>
      </div>
      <div className="grid side">
        <aside className="card">
          <h3 style={{ marginBottom: 8 }}>Sources</h3>
          <ErrorNote error={sources.error} />
          <ul className="list small">
            <li>
              <a href="#" onClick={(e) => { e.preventDefault(); setSource('') }} style={{ fontWeight: source ? 400 : 600 }}>All sources</a>
            </li>
            {sources.data?.sources.map((s) => (
              <li key={s.source}>
                <a href="#" onClick={(e) => { e.preventDefault(); setSource(s.source === source ? '' : s.source) }} style={{ fontWeight: s.source === source ? 600 : 400 }}>{s.source}</a>
                <div className="meta">{fmtNum(s.n)} items · latest {fmtAgo(s.last_published)}</div>
              </li>
            ))}
          </ul>
        </aside>
        <div className="stack">
          <div className="toolbar">
            {SCOPES.map((s) => (
              <span key={s.key} className={`chip ${scopes.includes(s.key) ? 'on' : ''}`} onClick={() => toggle(s.key)} role="button" tabIndex={0}>{s.label}</span>
            ))}
            <input className="input" style={{ flex: 1, minWidth: 200 }} placeholder="Search titles and summaries…" value={q} onChange={(e) => setQ(e.target.value)} />
          </div>
          {profileId && (
            <div className="toolbar">
              <span className={`chip ${forMe ? 'on' : ''}`} role="button" tabIndex={0} onClick={() => setForMe((v) => !v)}>Ranked for me (last 14 days)</span>
              {forMe && <span className="small muted">By meaning, labels, your companies and keywords. <Link to="/me">My setup</Link></span>}
            </div>
          )}
          {profileId && forMe ? (
            <Card title="For me">
              <ErrorNote error={ranked.error} />
              {ranked.loading && !ranked.data && <div className="small muted">Ranking…</div>}
              {ranked.data && !ranked.data.personalised && <div className="small muted">Embeddings are off (no Gemini key), so the ranking uses labels and keywords only.</div>}
              <ul className="list">{(ranked.data?.items ?? []).map((n) => <Row key={n.id} n={n} role={role} />)}</ul>
            </Card>
          ) : (<>
          <div className="toolbar">
            <select className="input" value={role} onChange={(e) => setRole(e.target.value)} aria-label="My focus">
              <option value="">All products</option>
              {Object.entries(status.data?.roles ?? {}).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </select>
            <span className={`chip ${important ? 'on' : ''}`} onClick={() => setImportant((v) => !v)} role="button" tabIndex={0}>Medium or high importance only</span>
            {(role || important) && <span className="small muted">Only labelled items are shown with these filters.</span>}
          </div>
          <ErrorNote error={news.error} />
          <Card title={source || 'All sources'}>
            {items.length === 0 && !news.loading && <div className="muted small">No items match.</div>}
            <ul className="list">{items.map((n) => <Row key={n.id} n={n} role={role} />)}</ul>
            {nextBefore && <div style={{ marginTop: 12 }}><button className="btn" onClick={loadMore}>Load older</button></div>}
          </Card>
          </>)}
        </div>
      </div>
    </>
  )
}
