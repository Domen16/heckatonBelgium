import { useEffect, useMemo, useRef, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { Check, Plus, Sparkles } from 'lucide-react'
import {
  api, type Backtest, type ChangePreview, type DetectorId, type ItemKind, type ItemState, type Op, type Option, type Profile,
  type ProfileIn, type ProfileItem, type Sensitivity, type SeriesLink, type Suggestion, type Watch,
} from '../api'
import { DETECTOR_LABEL, DETECTOR_TEXT, detectorIcon, Rarity } from '../components/Changes'
import { Card, ErrorNote } from '../components/ui'
import { fmtDayTime, fmtNum } from '../format'
import { usePoll } from '../hooks'
import { setProfileId, useProfile, useProfileId } from '../profile'
import { ONBOARDING_KEY } from './Welcome'

const KIND_ORDER: ItemKind[] = ['series', 'rule', 'product', 'item_type', 'market', 'company']
const KIND_HELP: Record<ItemKind, string> = {
  series: 'Graphs: used for your alerts, the chat and your daily view.',
  rule: 'Anomaly rules: serious and critical events of these rules go to your inbox, with a briefing.',
  product: 'News topics: news about these products ranks higher and can trigger an alert.',
  item_type: 'Kinds of news you care about most.',
  market: 'Markets: news about these countries or zones ranks higher.',
  company: 'Companies and organisations: news that names them is always alerted.',
}
const ORIGIN: Record<string, { label: string; title: string }> = {
  llm: { label: 'AI', title: 'Suggested by the language model from your description' },
  similarity: { label: 'Similar', title: 'Close to your description (text embeddings) or named in it' },
  dependency: { label: 'Moves with', title: 'Moves together with a graph you follow, or an alert on one' },
  user: { label: 'You', title: 'Added by you' },
}
const OPS: { op: Op; label: string }[] = [{ op: 'above', label: 'above' }, { op: 'below', label: 'below' }, { op: 'outside', label: 'beyond ±' }]
const EXAMPLES = [
  'I work on balancing: aFRR and mFRR activations, the imbalance price and how batteries bid. I prepare the monthly imbalance report.',
  'Key account manager for BSPs and aggregators. I need to know about their projects, consultation answers and anything on flexibility or storage.',
  'Market design: CRM auctions, market coupling and 15-minute products. I follow ACER and CREG decisions and EU network codes.',
]

type Items = Record<string, ProfileItem>
const k = (i: { kind: string; key: string }) => `${i.kind}:${i.key}`

function mergeItems(options: Option[], items: ProfileItem[]): Items {
  const out: Items = {}
  for (const o of options) out[k(o)] = { ...o, state: 'off', origin: null, reason: null, score: null }
  for (const i of items) out[k(i)] = { ...(out[k(i)] ?? {}), ...i, label: out[k(i)]?.label ?? i.label, group: out[k(i)]?.group ?? i.group }
  return out
}

function OriginTag({ origin }: { origin: string | null }) {
  if (!origin || !ORIGIN[origin]) return null
  return <span className="tag muted" title={ORIGIN[origin].title}>{ORIGIN[origin].label}</span>
}

function Related({ seriesId, follow }: { seriesId: string; follow: (key: string, reason: string) => void }) {
  const [open, setOpen] = useState(false)
  const [links, setLinks] = useState<SeriesLink[] | null>(null)
  const toggle = async () => {
    setOpen((o) => !o)
    if (!links) setLinks((await api.seriesLinks(seriesId)).links)
  }
  return (
    <>
      <button className="btn tiny" onClick={toggle}>{open ? 'Hide related' : 'Moves with…'}</button>
      {open && (
        <ul className="plain small" style={{ marginTop: 4 }}>
          {links === null && <li className="muted">Loading…</li>}
          {links?.length === 0 && <li className="muted">No graph moves clearly with this one over the last 90 days.</li>}
          {links?.map((l) => (
            <li key={l.series}>
              <button className="btn tiny" onClick={() => follow(`series:${l.series}`, `moves with ${seriesId}: ${l.text}`)}>Follow</button>{' '}
              {l.name} <span className="muted">— {l.text}</span>
            </li>
          ))}
        </ul>
      )}
    </>
  )
}

function ItemRow({ it, onState, follow }: { it: ProfileItem; onState: (s: ItemState) => void; follow: (key: string, reason: string) => void }) {
  return (
    <li>
      <label>
        <input type="checkbox" checked={it.state === 'track'} onChange={(e) => onState(e.target.checked ? 'track' : it.origin && it.origin !== 'user' ? 'maybe' : 'off')} />
        <span className={`t ${it.state === 'track' ? 'on' : ''}`}>{it.label}</span>
        {it.kind === 'series' && <span className="faint small">{it.group}</span>}
        <OriginTag origin={it.origin} />
      </label>
      {(it.reason || (it.kind === 'series' && it.state === 'track')) && (
        <div className="why">
          {it.reason && <span>{it.reason}</span>}
          {it.kind === 'series' && it.state === 'track' && <span style={{ marginLeft: 6 }}><Related seriesId={it.key} follow={follow} /></span>}
        </div>
      )}
    </li>
  )
}

function KindSection({ kind, title, items, setState, follow, addCompany }: {
  kind: ItemKind; title: string; items: ProfileItem[]; setState: (key: string, s: ItemState, origin?: string) => void
  follow: (key: string, reason: string) => void; addCompany?: (name: string) => void
}) {
  const [all, setAll] = useState(false)
  const [company, setCompany] = useState('')
  const byScore = (a: ProfileItem, b: ProfileItem) => (b.score ?? 0) - (a.score ?? 0) || a.label.localeCompare(b.label)
  const tracked = items.filter((i) => i.state === 'track').sort(byScore)
  const maybe = items.filter((i) => i.state === 'maybe').sort(byScore)
  const rest = items.filter((i) => i.state === 'off').sort((a, b) => a.group.localeCompare(b.group) || a.label.localeCompare(b.label))
  const row = (i: ProfileItem) => <ItemRow key={k(i)} it={i} onState={(s) => setState(k(i), s)} follow={follow} />
  return (
    <Card title={title} right={<span className="small muted">{tracked.length} followed</span>}>
      <p className="small muted" style={{ margin: '-6px 0 8px' }}>{KIND_HELP[kind]}</p>
      {tracked.length > 0 && <ul className="pick-list">{tracked.map(row)}</ul>}
      {tracked.length === 0 && <div className="small faint" style={{ padding: '4px 10px' }}>Nothing followed yet.</div>}
      {maybe.length > 0 && (
        <>
          <div className="subhead">Suggestions to add</div>
          <ul className="pick-list">{maybe.map(row)}</ul>
        </>
      )}
      {kind === 'company' && addCompany && (
        <form className="row" style={{ gap: 6, marginTop: 8 }} onSubmit={(e) => { e.preventDefault(); if (company.trim()) { addCompany(company.trim()); setCompany('') } }}>
          <input className="input" placeholder="Add a company or organisation (not a person)" value={company} onChange={(e) => setCompany(e.target.value)} style={{ flex: 1 }} maxLength={80} />
          <button className="btn" type="submit">Add</button>
        </form>
      )}
      {rest.length > 0 && (
        <div style={{ marginTop: 8 }}>
          <button className="btn ghost tiny" onClick={() => setAll((v) => !v)}>{all ? 'Hide the others' : `Show all ${rest.length} others`}</button>
          {all && <ul className="pick-list" style={{ marginTop: 6 }}>{rest.map(row)}</ul>}
        </div>
      )}
    </Card>
  )
}

function BacktestNote({ b, unit }: { b: Backtest | undefined; unit: string }) {
  if (!b) return <span className="muted small">…</span>
  if (!b.points) return <span className="small error-text">No data in the last {b.days} days</span>
  return (
    <span className="small" title={b.range ? `Range over the period: ${fmtNum(b.range.min)} to ${fmtNum(b.range.max)} ${unit}, median ${fmtNum(b.range.p50)}` : undefined}>
      Would have fired <b>{b.episodes}×</b> in {b.days} days ({b.per_week}/week){b.last ? `, last ${fmtDayTime(b.last)}` : ''}
      {b.note ? <span className="muted"> · {b.note}</span> : null}
    </span>
  )
}

function WatchRow({ w, series, pairs, onChange, onRemove }: {
  w: Watch; series: Option[]; pairs: Record<string, string>; onChange: (w: Watch) => void; onRemove: () => void
}) {
  const unit = series.find((s) => s.key === w.series_id)?.unit ?? w.unit ?? ''
  const timer = useRef<number | undefined>(undefined)
  const [busy, setBusy] = useState(false)
  // Re-run the back-test when the condition changes.
  useEffect(() => {
    window.clearTimeout(timer.current)
    timer.current = window.setTimeout(async () => {
      try {
        const r = await api.backtest({ series_id: w.series_id, minus_series: w.minus_series, op: w.op, level: w.level })
        onChange({ ...w, backtest: r.backtest })
      } catch { /* shown as missing */ }
    }, 500)
    return () => window.clearTimeout(timer.current)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [w.series_id, w.minus_series, w.op, w.level])
  const suggest = async (sensitivity: string) => {
    setBusy(true)
    try {
      const r = await api.backtest({ series_id: w.series_id, minus_series: w.minus_series, op: w.op, sensitivity })
      if (r.level !== null) onChange({ ...w, level: r.level, backtest: r.backtest, origin: 'user', sensitivity })
    } finally { setBusy(false) }
  }
  const pair = pairs[w.series_id]
  return (
    <li>
      <div className="row" style={{ gap: 6, flexWrap: 'wrap', alignItems: 'center' }}>
        <input type="checkbox" checked={w.enabled} onChange={(e) => onChange({ ...w, enabled: e.target.checked })} aria-label="Alert on" />
        <select className="input" value={w.series_id} onChange={(e) => onChange({ ...w, series_id: e.target.value, minus_series: null, backtest: undefined })} style={{ maxWidth: 260 }}>
          {series.map((s) => <option key={s.key} value={s.key}>{s.label}</option>)}
        </select>
        {pair && (
          <select className="input" value={w.minus_series ? 'miss' : 'value'} onChange={(e) => onChange({ ...w, minus_series: e.target.value === 'miss' ? pair : null, op: e.target.value === 'miss' ? 'outside' : w.op })}>
            <option value="value">value</option>
            <option value="miss">minus day-ahead forecast</option>
          </select>
        )}
        <select className="input" value={w.op} onChange={(e) => onChange({ ...w, op: e.target.value as Op })}>
          {OPS.map((o) => <option key={o.op} value={o.op}>{o.label}</option>)}
        </select>
        <input className="input" type="number" value={Number.isFinite(w.level) ? w.level : ''} step="any" style={{ width: 110 }}
          onChange={(e) => onChange({ ...w, level: Number(e.target.value), origin: 'user' })} aria-label="Level" />
        <span className="small">{unit}</span>
        <span className="seg" title="Set the level from the last 90 days of data">
          {['rare', 'weekly', 'daily'].map((s) => <button key={s} className={w.sensitivity === s ? 'on' : ''} disabled={busy} onClick={() => suggest(s)}>{s[0].toUpperCase() + s.slice(1)}</button>)}
        </span>
        <button className="btn tiny" onClick={onRemove} aria-label="Remove alert">Remove</button>
      </div>
      <div className="meta" style={{ marginLeft: 24 }}>
        <BacktestNote b={w.backtest} unit={unit} />
        {w.reason && <span> · {w.reason}</span>}
        {w.origin === 'llm' && <span> · <span className="tag muted" title="Direction and sensitivity from the language model; the level comes from the data">AI</span></span>}
        {typeof w.alerts === 'number' && w.alerts > 0 && <span> · {w.alerts} alerts so far ({w.liked ?? 0} useful, {w.disliked ?? 0} not)</span>}
        {w.hint && <span className="error-text"> · {w.hint}</span>}
      </div>
    </li>
  )
}

const SENSITIVITY: { key: Sensitivity; label: string; every: number }[] = [
  { key: 'rare', label: 'Only rare changes', every: 90 },
  { key: 'normal', label: 'Normal', every: 30 },
  { key: 'more', label: 'More', every: 10 },
]
const DETECTOR_ORDER: DetectorId[] = ['shift', 'record', 'trend', 'volatility', 'shape', 'decouple']

function ChangesCard({ on, setOn, sens, setSens, muted, setMuted, series, maybe }: {
  on: boolean; setOn: (v: boolean) => void; sens: Sensitivity; setSens: (v: Sensitivity) => void
  muted: DetectorId[]; setMuted: (v: DetectorId[]) => void; series: string[]; maybe: string[]
}) {
  const [preview, setPreview] = useState<ChangePreview | null>(null)
  const key = `${series.join()}|${maybe.join()}|${muted.join()}`
  useEffect(() => {
    const t = setTimeout(() => { api.findingsPreview({ series, maybe, muted }).then(setPreview).catch(() => setPreview(null)) }, 350)
    return () => clearTimeout(t)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key])
  const examples = preview?.levels[sens]?.examples ?? []
  return (
    <Card title="Changes in your graphs" right={
      <label className="switch"><input type="checkbox" checked={on} onChange={(e) => setOn(e.target.checked)} /><span>{on ? 'On' : 'Off'}</span></label>}>
      <p className="small muted" style={{ marginTop: 0 }}>
        Beyond fixed levels, six detectors check every graph you follow, its forecast errors and its price spreads, every 15 minutes:
        a level that shifted, wider swings, a steady trend, an unusual daily pattern, a long-time high or low, or two graphs that stopped moving together.
        Each change is measured against the graph's own last 13 months, so “about 1 in 30 days” means just that. Graphs that are only suggested, or that move with one you follow, must be three times rarer.
      </p>
      <div className={`sens-grid ${on ? '' : 'off'}`} role="radiogroup" aria-label="How often">
        {SENSITIVITY.map((o) => {
          const c = preview?.levels[o.key]?.count
          return (
            <button key={o.key} role="radio" aria-checked={sens === o.key} className={`sens-opt ${sens === o.key ? 'on' : ''}`} disabled={!on} onClick={() => setSens(o.key)}>
              <b>{o.label}</b>
              <span>About 1 in {o.every} days or rarer</span>
              <span className="count">{c === undefined ? '…' : c === 0 ? 'none' : `${c} alert${c === 1 ? '' : 's'}`}<small> in the last {preview?.days ?? 30} days</small></span>
            </button>
          )
        })}
      </div>
      {on && examples.length > 0 && (
        <div className="change-sec" style={{ marginTop: 12 }}>
          <h4>You would have heard about, for example</h4>
          <ul className="ref-list">
            {examples.slice(0, 3).map((x, i) => {
              const Icon = detectorIcon(x.detector)
              return <li key={i}><Icon className="ri" aria-hidden /><span className="rt">{x.title}</span><Rarity every={x.every_days} /></li>
            })}
          </ul>
        </div>
      )}
      {on && (
        <div className="det-grid">
          {DETECTOR_ORDER.map((d) => {
            const Icon = detectorIcon(d)
            const off = muted.includes(d)
            return (
              <label key={d} className={`det-opt ${off ? '' : 'on'}`}>
                <input type="checkbox" checked={!off} onChange={() => setMuted(off ? muted.filter((x) => x !== d) : [...muted, d])} />
                <Icon aria-hidden />
                <span><b>{DETECTOR_LABEL[d]}</b><small>{DETECTOR_TEXT[d]}</small></span>
              </label>
            )
          })}
        </div>
      )}
    </Card>
  )
}

export default function ProfilePage() {
  const profileId = useProfileId()
  const ctx = useProfile()
  const navigate = useNavigate()
  const [params] = useSearchParams()
  const onboarding = params.get('onboarding') === '1' && !profileId
  const opts = usePoll((s) => api.options(s), [])
  const existing = usePoll((s) => (profileId ? api.profile(profileId, s) : Promise.resolve(null)), [profileId])
  const [mode, setMode] = useState<'start' | 'edit'>('start')
  const [label, setLabel] = useState('')
  const [description, setDescription] = useState('')
  const [summary, setSummary] = useState('')
  const [keywords, setKeywords] = useState('')
  const [minImportance, setMinImportance] = useState<'high' | 'medium' | 'low'>('medium')
  const [newsAlerts, setNewsAlerts] = useState(true)
  const [changeAlerts, setChangeAlerts] = useState(true)
  const [sensitivity, setSensitivity] = useState<Sensitivity>('normal')
  const [muted, setMuted] = useState<DetectorId[]>([])
  const [items, setItems] = useState<Items>({})
  const [watches, setWatches] = useState<Watch[]>([])
  const [method, setMethod] = useState<Suggestion['method'] | null>(null)
  const [suggestion, setSuggestion] = useState<Suggestion | null>(null)
  const [busy, setBusy] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [saved, setSaved] = useState<string | null>(null)

  // Load a saved profile into the editor.
  useEffect(() => {
    const p = existing.data as Profile | null | undefined
    if (!p || !opts.data) return
    setLabel(p.label); setDescription(p.description); setSummary(p.summary ?? ''); setKeywords(p.keywords.join(', '))
    setMinImportance(p.min_importance); setNewsAlerts(p.news_alerts)
    setChangeAlerts(p.change_alerts ?? true); setSensitivity(p.change_sensitivity ?? 'normal'); setMuted(p.muted_detectors ?? [])
    setItems(mergeItems(opts.data.options, p.items)); setWatches(p.watches); setMode('edit')
  }, [existing.data, opts.data])
  useEffect(() => { if (existing.error?.includes('not found')) setProfileId(null) }, [existing.error])

  const seriesOptions = useMemo(() => (opts.data?.options ?? []).filter((o) => o.kind === 'series'), [opts.data])

  const apply = (s: Suggestion, ownLabel = label) => {
    setSuggestion(s); setMethod(s.method)
    if (!ownLabel.trim() || !profileId) setLabel(ownLabel.trim() || s.label || label)
    setSummary(s.summary); setKeywords(s.keywords.join(', ')); setMinImportance(s.min_importance)
    // Keep what the colleague chose themselves; take the rest from the suggestion.
    const mine = Object.values(items).filter((i) => i.origin === 'user')
    setItems(mergeItems(opts.data?.options ?? [], [...s.items, ...mine]))
    setWatches((w) => [...w.filter((x) => x.origin === 'user'), ...s.watches])
    setMode('edit')
  }

  // Coming from the welcome screen: the suggestion is already made.
  useEffect(() => {
    if (!onboarding || !opts.data) return
    const raw = sessionStorage.getItem(ONBOARDING_KEY)
    if (!raw) return
    try {
      const d = JSON.parse(raw) as { label: string; description: string; suggestion: Suggestion }
      setDescription(d.description)
      apply(d.suggestion, d.label)
    } catch { /* ignore a broken draft */ }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [onboarding, opts.data])

  const runSuggest = async () => {
    setBusy('suggest'); setError(null); setSaved(null)
    try {
      apply(await api.suggestProfile(description))
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    } finally { setBusy(null) }
  }

  const setState = (key: string, state: ItemState, origin?: string) =>
    setItems((m) => ({ ...m, [key]: { ...m[key], state, origin: (origin as ProfileItem['origin']) ?? m[key]?.origin ?? 'user' } }))
  const follow = (key: string, reason: string) => setItems((m) => m[key] ? { ...m, [key]: { ...m[key], state: 'track', origin: m[key].origin ?? 'dependency', reason: m[key].reason ?? reason } } : m)
  const addCompany = (name: string) => setItems((m) => ({ ...m, [`company:${name}`]: { kind: 'company', key: name, label: name, group: 'Companies', state: 'track', origin: 'user', reason: 'added by you', score: null } }))

  const addWatch = async () => {
    const first = Object.values(items).find((i) => i.kind === 'series' && i.state === 'track')?.key ?? seriesOptions[0]?.key
    if (!first) return
    const w: Watch = { series_id: first, minus_series: null, op: 'outside', level: 0, enabled: true, origin: 'user', reason: null, sensitivity: 'weekly' }
    const r = await api.backtest({ ...w, sensitivity: 'weekly' })
    setWatches((ws) => [...ws, { ...w, level: r.level ?? 0, backtest: r.backtest }])
  }

  const payload = (): ProfileIn => ({
    label: label.trim() || 'My profile', description, summary: summary || null,
    keywords: keywords.split(',').map((x) => x.trim()).filter(Boolean).slice(0, 12),
    min_importance: minImportance, news_alerts: newsAlerts,
    change_alerts: changeAlerts, change_sensitivity: sensitivity, muted_detectors: muted,
    items: Object.values(items).filter((i) => i.state !== 'off'),
    watches: watches.filter((w) => Number.isFinite(w.level)).map(({ backtest: _b, alerts: _a, liked: _l, disliked: _d, hint: _h, label: _lb, unit: _u, ...w }) => w),
    suggestion: profileId ? undefined : suggestion,
  })

  const save = async () => {
    setBusy('save'); setError(null)
    try {
      if (profileId) {
        await api.updateProfile(profileId, payload())
        existing.refresh()
        ctx.refresh()
        setSaved('Saved.')
      } else {
        const r = await api.createProfile(payload())
        sessionStorage.removeItem(ONBOARDING_KEY)
        setProfileId(r.id)
        navigate('/?welcome=1', { replace: true })
        return
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    } finally { setBusy(null) }
  }

  const remove = async () => {
    if (!profileId || !window.confirm('Delete your profile, its alerts and its settings? This cannot be undone.')) return
    await api.deleteProfile(profileId)
    setProfileId(null)
    navigate('/welcome', { replace: true })
    setMode('start'); setItems({}); setWatches([]); setLabel(''); setDescription(''); setSummary(''); setKeywords('')
  }

  const kinds = opts.data?.kinds
  const byKind = (kind: ItemKind) => Object.values(items).filter((i) => i.kind === kind)

  return (
    <>
      <div className="page-head">
        <div>
          {onboarding && mode === 'edit' && <div className="setup-steps"><span><Check size={13} /> Describe</span><span>→</span><span className="on">Review</span><span>→</span><span>Dashboard</span></div>}
          <h1>{onboarding && mode === 'edit' ? 'Here is what we suggest' : 'My setup'}</h1>
          <p>{onboarding && mode === 'edit'
            ? 'Followed items drive your dashboard, inbox, news ranking and chat. Each comes with a reason. Untick what does not fit, add suggestions that do, then save.'
            : 'Describe your work in your own words. The assistant suggests which graphs, news topics, markets and companies to follow, and sets alert levels from the data. You decide, and you can change everything later.'}</p>
        </div>
      </div>
      <ErrorNote error={opts.error} />

      <Card title="Your work" right={profileId ? <Link className="btn" to="/">Open my dashboard</Link> : undefined}>
        <div className="stack" style={{ gap: 8 }}>
          <label className="small">Role title (no names)
            <input className="input" style={{ width: '100%' }} value={label} maxLength={80} placeholder="e.g. Balancing analyst" onChange={(e) => setLabel(e.target.value)} />
          </label>
          <label className="small">What do you work on? Which products, markets, companies, reports or decisions?
            <textarea className="input" style={{ width: '100%', minHeight: 110 }} value={description} maxLength={4000}
              placeholder="Describe the work, not the person: no names or contact details." onChange={(e) => setDescription(e.target.value)} />
          </label>
          {!description && (
            <div className="small muted">
              Examples:{' '}
              {EXAMPLES.map((x, i) => <button key={i} className="btn tiny" style={{ margin: 2 }} onClick={() => setDescription(x)}>{x.slice(0, 48)}…</button>)}
            </div>
          )}
          <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
            <button className={`btn ${mode === 'edit' ? '' : 'primary'}`} disabled={busy !== null || description.trim().length < 15} onClick={runSuggest}>
              {busy === 'suggest' ? <><span className="spinner" /> Thinking… (up to a minute)</> : <><Sparkles /> {mode === 'edit' ? 'Suggest again from this text' : 'Suggest what to follow'}</>}
            </button>
            {mode === 'start' && <button className="btn" onClick={() => { setItems(mergeItems(opts.data?.options ?? [], [])); setMode('edit') }}>Skip: I will choose myself</button>}
          </div>
          {method && (
            <div className="small muted">
              Suggested {method.llm ? `by ${method.llm}` : 'without a language model'}
              {method.embeddings ? `, ranked by similarity with ${method.embeddings}` : ''}
              {method.links ? ', plus graphs that move with the ones you follow' : ''}.
              {method.llm_error && <span className="error-text"> The language model failed ({method.llm_error.slice(0, 120)}), so these come from similarity only.</span>}
              {' '}The text you enter is sent to the language model provider.
            </div>
          )}
          {mode === 'edit' && (
            <>
              <label className="small">Summary
                <input className="input" style={{ width: '100%' }} value={summary} maxLength={400} onChange={(e) => setSummary(e.target.value)} />
              </label>
              <label className="small">News keywords (comma-separated, any language)
                <input className="input" style={{ width: '100%' }} value={keywords} onChange={(e) => setKeywords(e.target.value)} />
              </label>
            </>
          )}
          <ErrorNote error={error} />
        </div>
      </Card>

      {mode === 'edit' && kinds && (
        <>
          <div className="grid two" style={{ marginTop: 16 }}>
            {KIND_ORDER.map((kind) => (
              <KindSection key={kind} kind={kind} title={kinds[kind]} items={byKind(kind)} setState={setState} follow={follow}
                addCompany={kind === 'company' ? addCompany : undefined} />
            ))}
          </div>

          <div style={{ marginTop: 16 }}>
            <ChangesCard on={changeAlerts} setOn={setChangeAlerts} sens={sensitivity} setSens={setSensitivity} muted={muted} setMuted={setMuted}
              series={byKind('series').filter((i) => i.state === 'track').map((i) => i.key)}
              maybe={byKind('series').filter((i) => i.state === 'maybe').map((i) => i.key)} />
          </div>

          <div style={{ marginTop: 16 }}>
            <Card title="My alert levels" right={<button className="btn" onClick={addWatch}><Plus /> Add an alert</button>}>
              <p className="small muted" style={{ marginTop: 0 }}>
                An alert fires when a graph crosses your level; a run of crossings counts once. Rare, Weekly and Daily set the level from the last 90 days of data, and every level shows how often it would have fired. The language model only picks the graph and the direction, never the number.
              </p>
              {watches.length === 0 && <div className="small muted">No alert levels yet.</div>}
              <ul className="list">
                {watches.map((w, i) => (
                  <WatchRow key={w.id ?? `new-${i}`} w={w} series={seriesOptions} pairs={opts.data?.forecast_pairs ?? {}}
                    onChange={(nw) => setWatches((ws) => ws.map((x, j) => (j === i ? nw : x)))}
                    onRemove={() => setWatches((ws) => ws.filter((_, j) => j !== i))} />
                ))}
              </ul>
            </Card>
          </div>

          <div style={{ marginTop: 16 }}>
            <Card title="News alerts">
              <div className="row" style={{ gap: 12, flexWrap: 'wrap', alignItems: 'center' }}>
                <label className="row" style={{ gap: 6 }}><input type="checkbox" checked={newsAlerts} onChange={(e) => setNewsAlerts(e.target.checked)} /> Send me news that fits my setup</label>
                <label className="small">Lowest importance
                  <select className="input" value={minImportance} onChange={(e) => setMinImportance(e.target.value as 'high' | 'medium' | 'low')} style={{ marginLeft: 6 }}>
                    <option value="high">High only</option>
                    <option value="medium">Medium and high</option>
                    <option value="low">Low, medium and high</option>
                  </select>
                </label>
              </div>
              <p className="small muted">
                News is matched by meaning (text embeddings, across English, Dutch, French and German), by its labels and by your companies and keywords: no language model reads each item for you. The same story in another language is sent once. Your “Useful” and “Not for me” in the inbox move the ranking towards what you find useful.
              </p>
            </Card>
          </div>

          <div className="sticky-save">
            <button className="btn primary" disabled={busy !== null} onClick={save}>{busy === 'save' ? 'Saving…' : profileId ? 'Save changes' : 'Save and open my dashboard'}</button>
            <span className="small muted">
              {Object.values(items).filter((i) => i.state === 'track').length} followed · {watches.filter((w) => w.enabled).length} alert levels
            </span>
            {saved && <span className="small" style={{ color: 'var(--good-text)' }}><Check size={13} /> {saved}</span>}
            <span className="spacer" />
            {profileId && <button className="btn ghost danger" onClick={remove}>Delete my profile</button>}
          </div>
        </>
      )}
    </>
  )
}
