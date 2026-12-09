import { ThumbsDown, ThumbsUp } from 'lucide-react'
import { useState, type ReactNode } from 'react'
import { api, type Briefing, type ChatSource, type Fact, type MatchedNews, type NewsLabels, type Sentence } from '../api'
import { fmtDayTime } from '../format'
import { Badge } from './ui'

const LABELER: Record<string, string> = { human: 'reviewed by a colleague', claude: 'labelled by Claude (teacher)', local: 'labelled by the local model' }

/** Importance + products from the classifier. Text labels, never colour alone. */
export function LabelChips({ n }: { n: NewsLabels }) {
  if (!n.importance) return <span className="tag muted" title="Not classified yet">unlabelled</span>
  const imp = n.importance === 'none' ? 'Not relevant' : `${n.importance[0].toUpperCase()}${n.importance.slice(1)} importance`
  return (
    <>
      <span className={`tag imp-${n.importance}`} title={n.labeler ? LABELER[n.labeler] : undefined}>
        {imp}{n.labeler === 'human' ? ' ✓' : ''}
      </span>
      {(n.products ?? []).map((p) => <span key={p} className="tag">{p}</span>)}
      {n.item_type && n.item_type !== 'news' && n.item_type !== 'other' && <span className="tag muted">{n.item_type}</span>}
    </>
  )
}

/** Thumbs up/down that posts feedback once. */
export function Thumbs({ onVote, upLabel = 'Relevant', downLabel = 'Not relevant' }: { onVote: (r: 1 | -1) => Promise<unknown>; upLabel?: string; downLabel?: string }) {
  const [state, setState] = useState<'idle' | 'busy' | 'up' | 'down' | 'error'>('idle')
  const vote = async (r: 1 | -1) => {
    setState('busy')
    try {
      await onVote(r)
      setState(r > 0 ? 'up' : 'down')
    } catch {
      setState('error')
    }
  }
  if (state === 'up' || state === 'down') return <span className="small muted">Thanks: marked {state === 'up' ? upLabel.toLowerCase() : downLabel.toLowerCase()}</span>
  return (
    <span className="thumbs">
      <button className="btn tiny" disabled={state === 'busy'} onClick={() => vote(1)} aria-label={upLabel}><ThumbsUp /> {upLabel}</button>
      <button className="btn tiny" disabled={state === 'busy'} onClick={() => vote(-1)} aria-label={downLabel}><ThumbsDown /> {downLabel}</button>
      {state === 'error' && <span className="small error-text">Could not save</span>}
    </span>
  )
}

/** Text with [F1] / [N2] / [3] markers turned into superscript links. */
export function Cited({ text, href }: { text: string; href: (id: string) => string | undefined }) {
  const parts: ReactNode[] = []
  const re = /\[([FN]?\d+)\]/g
  let last = 0
  let m: RegExpExecArray | null
  while ((m = re.exec(text))) {
    if (m.index > last) parts.push(text.slice(last, m.index))
    const id = m[1]
    const h = href(id)
    parts.push(<sup key={m.index} className="cite">{h ? <a href={h}>{id}</a> : id}</sup>)
    last = m.index + m[0].length
  }
  if (last < text.length) parts.push(text.slice(last))
  return <>{parts}</>
}

function SentenceLine({ s }: { s: Sentence }) {
  return (
    <li>
      {s.kind === 'interpretation' && <span className="tag muted">interpretation</span>} {s.text}{' '}
      {s.cites.map((c) => <sup key={c} className="cite"><a href={`#${c}`}>{c}</a></sup>)}
    </li>
  )
}

function FactRow({ f }: { f: Fact }) {
  return (
    <li id={f.id}>
      <span className="mono small muted">{f.id}</span> {f.text}
      <div className="meta">
        <span>{f.analyst}</span>
        <span>· {f.url ? <a href={f.url} target="_blank" rel="noreferrer">{f.source}</a> : f.source}</span>
        {f.quality === 'provisional' && <span>· <Badge kind="neutral" title="Not yet validated by Elia; may be revised">Provisional</Badge></span>}
      </div>
    </li>
  )
}

function NewsMatchRow({ n, eventId }: { n: MatchedNews; eventId: number }) {
  return (
    <li id={n.ref}>
      <span className="mono small muted">{n.ref}</span>{' '}
      {n.url ? <a className="title" href={n.url} target="_blank" rel="noreferrer noopener">{n.title}</a> : <span className="title">{n.title}</span>}
      <div className="meta">
        <span>{n.source}</span>
        <span>· {n.published_at ? fmtDayTime(n.published_at) : 'no date'}</span>
        {n.also.length > 0 && <span>· also reported by {n.also.map((a) => a.source).join(', ')}</span>}
      </div>
      <div className="row" style={{ gap: 6, marginTop: 4, flexWrap: 'wrap' }}>
        <LabelChips n={n} />
        <span className="small muted">Matched on: {n.why.join('; ') || 'time only'}</span>
      </div>
      <div style={{ marginTop: 4 }}>
        <Thumbs upLabel="Related" downLabel="Unrelated" onVote={(r) => api.feedback('event_news', n.id, r, eventId)} />
      </div>
    </li>
  )
}

export function BriefingView({ b, llmReady, onWrite, writing }: { b: Briefing; llmReady: boolean; onWrite: () => void; writing: boolean }) {
  const nar = b.narrative
  const analysts = b.news.analysts.length
  return (
    <div className="stack">
      <section className="card">
        <div className="card-head">
          <h2>Briefing</h2>
          <div className="row">
            {b.provider && <span className="small muted">Written by {b.model} · {fmtDayTime(b.created_at)}</span>}
            <button className="btn" disabled={!llmReady || writing} onClick={onWrite}
              title={llmReady ? 'Ask the writer for a new briefing' : 'Needs GEMINI_API_KEY or ANTHROPIC_API_KEY in .env'}>
              {writing ? 'Writing…' : nar ? 'Rewrite' : 'Write with AI'}
            </button>
          </div>
        </div>
        {nar ? (
          <>
            {nar.headline && <h3 style={{ margin: '4px 0 8px' }}>{nar.headline}</h3>}
            <ul className="plain">{nar.summary.map((s, i) => <SentenceLine key={i} s={s} />)}</ul>
            {nar.drivers.length > 0 && (
              <>
                <h4>What may explain it</h4>
                <ul className="plain">{nar.drivers.map((s, i) => <SentenceLine key={i} s={s} />)}</ul>
              </>
            )}
            {nar.unknowns.length > 0 && (
              <>
                <h4>What we don't know</h4>
                <ul className="plain">{nar.unknowns.map((u, i) => <li key={i}>{u}</li>)}</ul>
              </>
            )}
            {b.checks && (
              <div className="row small" style={{ marginTop: 10, flexWrap: 'wrap' }}>
                {b.checks.ok
                  ? <Badge kind="good">Verified</Badge>
                  : <Badge kind="warning">{b.checks.dropped.length} sentence{b.checks.dropped.length === 1 ? '' : 's'} removed</Badge>}
                <span className="muted">
                  Every sentence cites a fact or news item, and every number was checked against what it cites
                  {b.checks.attempts && b.checks.attempts > 1 ? ` (draft rewritten ${b.checks.attempts - 1}×)` : ''}.
                </span>
              </div>
            )}
            {b.checks && b.checks.dropped.length > 0 && (
              <details className="small" style={{ marginTop: 6 }}>
                <summary>Removed by the verifier</summary>
                <ul>{b.checks.dropped.map((d, i) => <li key={i}>“{d.text}”: {d.problems.join('; ')}</li>)}</ul>
              </details>
            )}
            {b.id && <div style={{ marginTop: 8 }}><Thumbs upLabel="Useful" downLabel="Not useful" onVote={(r) => api.feedback('briefing', b.id!, r)} /></div>}
          </>
        ) : (
          <p className="small muted">
            {b.error ? <span className="error-text">The writer failed: {b.error}. </span> : null}
            {llmReady ? 'No written briefing yet. ' : 'No LLM configured, so this briefing is facts-only. '}
            The facts below come from {analysts} specialist analyst{analysts === 1 ? '' : 's'} (plain code), each with its source.
          </p>
        )}
      </section>

      <section className="card">
        <div className="card-head"><h2>Facts from the analysts</h2><span className="small muted">{b.news.analysts.join(' · ')}</span></div>
        <ul className="list">{b.facts.map((f) => <FactRow key={f.id} f={f} />)}</ul>
      </section>

      <section className="card">
        <div className="card-head">
          <h2>Possibly related news</h2>
          <span className="small muted">{b.news.n_candidates} items checked · {b.news.labelled} classified</span>
        </div>
        {b.news.items.length === 0 ? (
          <p className="small">
            Nothing found that matches this event: no news item from {fmtDayTime(b.news.window.start)} to {fmtDayTime(b.news.window.end)} scored above zero
            {b.news.products.length > 0 ? ` for ${b.news.products.join(', ')}` : ''}. Feeds only reach back a few weeks.
          </p>
        ) : (
          <ul className="list">{b.news.items.map((n) => <NewsMatchRow key={n.id} n={n} eventId={b.event_id} />)}</ul>
        )}
        <div className="card-foot">Ranked by the classifier's labels (importance, matching products, Belgian market), keywords in four languages and time. The same story from several outlets is shown once. Your 👍/👎 re-ranks it and becomes training data.</div>
      </section>
    </div>
  )
}

export function SourceList({ sources, idPrefix = 'src-' }: { sources: ChatSource[]; idPrefix?: string }) {
  if (!sources.length) return null
  return (
    <ol className="sources small">
      {sources.map((s) => (
        <li key={s.n} id={`${idPrefix}${s.n}`} value={s.n}>
          {s.url ? <a href={s.url} target={s.url.startsWith('/') ? undefined : '_blank'} rel="noreferrer">{s.title}</a> : s.title}
          <span className="muted"> · {s.kind === 'news' ? s.publisher : s.kind === 'event' ? 'anomaly event' : s.publisher}{s.date ? ` · ${s.date}` : ''}</span>
        </li>
      ))}
    </ol>
  )
}
