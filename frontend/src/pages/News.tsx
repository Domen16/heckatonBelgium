import { useEffect, useState } from 'react'
import { api, type NewsItem } from '../api'
import { Card, ErrorNote, NewsRow } from '../components/ui'
import { fmtAgo, fmtNum } from '../format'
import { usePoll } from '../hooks'

const SCOPES = [
  { key: 'energy', label: 'Energy press' },
  { key: 'regulator', label: 'EU institutions' },
  { key: 'tso', label: 'Elia' },
  { key: 'general', label: 'General news' },
]

export default function News() {
  const [scopes, setScopes] = useState<string[]>(['energy', 'regulator', 'tso'])
  const [source, setSource] = useState('')
  const [q, setQ] = useState('')
  const [qDebounced, setQDebounced] = useState('')
  const [more, setMore] = useState<NewsItem[]>([])
  const [nextBefore, setNextBefore] = useState<string | null>(null)

  useEffect(() => {
    const t = window.setTimeout(() => setQDebounced(q), 300)
    return () => window.clearTimeout(t)
  }, [q])

  const params = { limit: 50, scope: scopes.join(',') || undefined, source: source || undefined, q: qDebounced || undefined }
  const news = usePoll((s) => api.news(params, s), [scopes.join(','), source, qDebounced], 120000)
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
          <p>Items from open RSS/Atom feeds and Elia's open-data announcements, polled every 15 minutes. Feeds only carry recent items, so the archive grows from the day the collector started. Relevance scoring comes later.</p>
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
          <ErrorNote error={news.error} />
          <Card title={source || 'All sources'}>
            {items.length === 0 && !news.loading && <div className="muted small">No items match.</div>}
            <ul className="list">{items.map((n) => <NewsRow key={n.id} n={n} />)}</ul>
            {nextBefore && <div style={{ marginTop: 12 }}><button className="btn" onClick={loadMore}>Load older</button></div>}
          </Card>
        </div>
      </div>
    </>
  )
}
