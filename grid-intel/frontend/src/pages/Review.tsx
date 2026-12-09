import { useEffect, useMemo, useState } from 'react'
import { api, type Agreement, type LabelIn, type LabelRow, type ReviewItem } from '../api'
import { Card, ErrorNote } from '../components/ui'
import { fmtDayTime, fmtNum } from '../format'
import { usePoll } from '../hooks'

const MODES = [
  { key: 'disagree', label: 'Local model and Claude disagree' },
  { key: 'unreviewed', label: 'Newest unreviewed' },
  { key: 'random', label: 'Random' },
]
const PAIRS: Record<string, string> = {
  local_vs_claude: 'Local vs Claude',
  local_vs_human: 'Local vs colleagues',
  claude_vs_human: 'Claude vs colleagues',
}
const pct = (v: number | null | undefined) => (v === null || v === undefined ? '–' : `${Math.round(v * 100)}%`)

function start(item: ReviewItem): LabelIn {
  const l: LabelRow | undefined = item.labels.claude ?? item.labels.local
  return {
    importance: l?.importance ?? '', products: l?.products ?? [], item_type: l?.item_type ?? 'news',
    markets: l?.markets ?? [], companies: l?.companies ?? [], stance: l?.stance ?? 'no position',
  }
}

function Toggle({ options, value, onChange }: { options: string[]; value: string[]; onChange: (v: string[]) => void }) {
  return (
    <div className="row" style={{ flexWrap: 'wrap', gap: 6 }}>
      {options.map((o) => (
        <span key={o} role="button" tabIndex={0} className={`chip ${value.includes(o) ? 'on' : ''}`}
          onClick={() => onChange(value.includes(o) ? value.filter((x) => x !== o) : [...value, o])}>{o}</span>
      ))}
    </div>
  )
}

function OtherLabel({ who, l }: { who: string; l?: LabelRow }) {
  if (!l) return <div className="small muted">{who}: no label</div>
  return (
    <div className="small">
      <strong>{who}</strong>: {l.importance}{l.products.length ? ` · ${l.products.join(', ')}` : ''} · {l.item_type}
      {l.companies.length ? ` · ${l.companies.join(', ')}` : ''}
      {l.reason && <div className="muted">“{l.reason}”</div>}
    </div>
  )
}

export default function Review() {
  const status = usePoll((s) => api.aiStatus(s), [])
  const [mode, setMode] = useState('disagree')
  const queue = usePoll((s) => api.reviewQueue(mode, s), [mode])
  const stats = usePoll((s) => api.aiStats(s), [], 60000)
  const [idx, setIdx] = useState(0)
  const [form, setForm] = useState<LabelIn | null>(null)
  const [saved, setSaved] = useState(0)
  const [error, setError] = useState<string | null>(null)
  const items = queue.data?.items ?? []
  const item = items[idx]
  const tax = status.data?.taxonomy

  useEffect(() => { setIdx(0) }, [queue.data])
  useEffect(() => { setForm(item ? start(item) : null) }, [item])

  const save = async () => {
    if (!item || !form || !form.importance) return
    setError(null)
    try {
      await api.saveLabel(item.id, { ...form, products: form.importance === 'none' ? [] : form.products })
      setSaved((n) => n + 1)
      setIdx((i) => i + 1)
      stats.refresh()
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    }
  }

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (!form || (e.target as HTMLElement).tagName === 'INPUT' || (e.target as HTMLElement).tagName === 'SELECT') return
      const imp = { '1': 'high', '2': 'medium', '3': 'low', '4': 'none' }[e.key]
      if (imp) setForm({ ...form, importance: imp })
      else if (e.key === 'Enter') save()
      else if (e.key === 's') setIdx((i) => i + 1)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  })

  const agreement = useMemo(() => Object.entries(stats.data?.agreement ?? {}) as [string, Agreement][], [stats.data])

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Review labels</h1>
          <p>
            Colleagues' labels are the gold standard: they override Claude and the local model everywhere, form the test set the
            local model is scored on, and the corrections become training data (and preference pairs) for the next fine-tune.
            Shortcuts: 1–4 sets importance, Enter saves, S skips.
          </p>
        </div>
      </div>

      <div className="grid side-right">
        <div className="stack">
          <div className="toolbar">
            <div className="seg">
              {MODES.map((m) => <button key={m.key} className={mode === m.key ? 'on' : ''} onClick={() => setMode(m.key)}>{m.label}</button>)}
            </div>
            <span className="small muted">{items.length ? `${Math.min(idx + 1, items.length)} of ${items.length}` : ''}{saved ? ` · ${saved} saved this session` : ''}</span>
          </div>
          <ErrorNote error={queue.error || error} />
          {!item && !queue.loading && (
            <Card title="Nothing to review here">
              <p className="small muted">{mode === 'disagree' ? 'No items where the local model and Claude disagree on relevance. Both need to have labelled an item first.' : 'The queue is empty.'}</p>
            </Card>
          )}
          {item && form && tax && (
            <section className="card">
              <div className="small muted">{item.source} · {item.published_at ? fmtDayTime(item.published_at) : 'no date'} · {item.language?.toUpperCase()}</div>
              <h2 style={{ margin: '6px 0' }}>{item.url ? <a href={item.url} target="_blank" rel="noreferrer">{item.title}</a> : item.title}</h2>
              {item.summary && <p className="small" style={{ maxHeight: 160, overflow: 'auto' }}>{item.summary}</p>}
              <div className="stack" style={{ gap: 4, margin: '10px 0' }}>
                <OtherLabel who="Claude" l={item.labels.claude} />
                <OtherLabel who="Local model" l={item.labels.local} />
              </div>
              <dl className="kv form">
                <dt>Importance</dt>
                <dd><div className="seg">{tax.importance.map((v, i) => (
                  <button key={v} className={form.importance === v ? 'on' : ''} onClick={() => setForm({ ...form, importance: v })}>{i + 1} {v}</button>
                ))}</div></dd>
                <dt>Products</dt><dd><Toggle options={tax.products} value={form.products} onChange={(v) => setForm({ ...form, products: v })} /></dd>
                <dt>Type</dt>
                <dd><select className="input" value={form.item_type} onChange={(e) => setForm({ ...form, item_type: e.target.value })}>
                  {tax.item_types.map((t) => <option key={t}>{t}</option>)}</select></dd>
                <dt>Markets</dt><dd><Toggle options={tax.markets} value={form.markets} onChange={(v) => setForm({ ...form, markets: v })} /></dd>
                <dt>Companies</dt>
                <dd><input className="input" style={{ width: '100%' }} value={form.companies.join(', ')} placeholder="Organisations only, comma-separated; never people"
                  onChange={(e) => setForm({ ...form, companies: e.target.value.split(',').map((c) => c.trim()).filter(Boolean) })} /></dd>
                <dt>Stance</dt>
                <dd><select className="input" value={form.stance} onChange={(e) => setForm({ ...form, stance: e.target.value })}>
                  {tax.stances.map((t) => <option key={t}>{t}</option>)}</select></dd>
              </dl>
              <div className="row" style={{ marginTop: 12 }}>
                <button className="btn primary" disabled={!form.importance} onClick={save}>Save (Enter)</button>
                <button className="btn" onClick={() => setIdx((i) => i + 1)}>Skip (S)</button>
              </div>
            </section>
          )}
        </div>

        <aside className="stack">
          <Card title="Labels">
            <ErrorNote error={stats.error} />
            {stats.data && (
              <dl className="kv">
                <dt>Colleagues</dt><dd>{fmtNum(stats.data.by_labeler.human ?? 0)}</dd>
                <dt>Claude (teacher)</dt><dd>{fmtNum(stats.data.by_labeler.claude ?? 0)}</dd>
                <dt>Local model</dt><dd>{fmtNum(stats.data.by_labeler.local ?? 0)}</dd>
                <dt>Not yet labelled</dt><dd>{fmtNum(stats.data.unlabelled)}</dd>
              </dl>
            )}
          </Card>
          <Card title="How well do they agree?" foot="Rel.: same relevant / not relevant call. Imp.: same importance level. Prod.: F1 over the product tags.">
            <div className="table-wrap">
              <table className="data">
                <thead><tr><th /><th className="num" title="Items both labelled">n</th><th className="num" title="Relevant vs not relevant agrees">Rel.</th><th className="num" title="Same importance level">Imp.</th><th className="num" title="F1 over product tags">Prod.</th></tr></thead>
                <tbody>
                  {agreement.map(([k, a]) => (
                    <tr key={k}><td className="small">{PAIRS[k] ?? k}</td><td className="num">{a.n}</td><td className="num">{pct(a.relevant_accuracy)}</td>
                      <td className="num">{pct(a.importance_exact)}</td><td className="num">{pct(a.products_f1)}</td></tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>
          <Card title="Training data" foot={<>Download for the LoRA trainer: <a href="/api/ai/training-data?split=train">train</a> · <a href="/api/ai/training-data?split=valid">valid</a> · <a href="/api/ai/training-data?split=test">test</a> · <a href="/api/ai/training-data?split=dpo">DPO pairs</a>. See training/README.md.</>}>
            {stats.data && (
              <dl className="kv">
                <dt>Train (Claude labels)</dt><dd>{fmtNum(stats.data.splits.train)}</dd>
                <dt>Validation</dt><dd>{fmtNum(stats.data.splits.valid)}</dd>
                <dt>Test (colleagues' labels)</dt><dd>{fmtNum(stats.data.splits.test)}</dd>
                <dt>Preference pairs</dt><dd>{fmtNum(stats.data.splits.dpo)}</dd>
                <dt>Feedback</dt><dd>{Object.entries(stats.data.feedback).map(([k, v]) => `${k} ${v.up} up, ${v.down} down`).join(' · ') || 'none yet'}</dd>
              </dl>
            )}
          </Card>
        </aside>
      </div>
    </>
  )
}
