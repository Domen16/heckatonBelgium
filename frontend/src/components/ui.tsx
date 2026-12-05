import type { ReactNode } from 'react'
import { Link } from 'react-router-dom'
import type { EventItem, NewsItem } from '../api'
import { fmtAgo, fmtDayTime, fmtNum, fmtSpan, fmtWhen, digitsFor } from '../format'

export type StatusKind = 'good' | 'warning' | 'serious' | 'critical' | 'neutral'

const ICONS: Record<StatusKind, ReactNode> = {
  good: <svg viewBox="0 0 16 16" aria-hidden><circle cx="8" cy="8" r="7" fill="currentColor" /><path d="M4.8 8.2 7 10.3l4.2-4.6" stroke="#fff" strokeWidth="1.8" fill="none" strokeLinecap="round" strokeLinejoin="round" /></svg>,
  warning: <svg viewBox="0 0 16 16" aria-hidden><path d="M8 1.5 15 14H1z" fill="currentColor" /><path d="M8 6v3.6" stroke="#0b0b0b" strokeWidth="1.7" strokeLinecap="round" /><circle cx="8" cy="11.8" r="1" fill="#0b0b0b" /></svg>,
  serious: <svg viewBox="0 0 16 16" aria-hidden><path d="M8 1 15 8 8 15 1 8z" fill="currentColor" /><path d="M8 4.8v3.8" stroke="#fff" strokeWidth="1.7" strokeLinecap="round" /><circle cx="8" cy="11" r="1" fill="#fff" /></svg>,
  critical: <svg viewBox="0 0 16 16" aria-hidden><path d="M5.1 1h5.8L15 5.1v5.8L10.9 15H5.1L1 10.9V5.1z" fill="currentColor" /><path d="M8 4.5v4.2" stroke="#fff" strokeWidth="1.8" strokeLinecap="round" /><circle cx="8" cy="11.3" r="1" fill="#fff" /></svg>,
  neutral: <svg viewBox="0 0 16 16" aria-hidden><circle cx="8" cy="8" r="5" fill="currentColor" /></svg>,
}

/** Status is always icon + label, never colour alone. */
export function Badge({ kind, children, title }: { kind: StatusKind; children: ReactNode; title?: string }) {
  return (
    <span className={`badge ${kind}`} title={title}>
      {ICONS[kind]}
      {children}
    </span>
  )
}

export function SeverityBadge({ severity }: { severity: EventItem['severity'] }) {
  const label = severity === 'critical' ? 'Critical' : severity === 'serious' ? 'Serious' : 'Warning'
  return <Badge kind={severity}>{label}</Badge>
}

export function QualityBadge({ quality }: { quality: string | null | undefined }) {
  if (!quality) return null
  const q = quality.toLowerCase()
  if (q === 'validated') return <Badge kind="good">Validated</Badge>
  if (q.includes('issue')) return <Badge kind="serious" title="Elia flags a data issue for this interval">Data issue</Badge>
  return <Badge kind="neutral" title="Provisional value, may be revised">Provisional</Badge>
}

export function FreshBadge({ ts, maxAgeMin, now }: { ts: string | null | undefined; maxAgeMin: number; now: number }) {
  if (!ts) return <Badge kind="neutral">No data</Badge>
  const ageMin = (now - new Date(ts).getTime()) / 60000
  return ageMin <= maxAgeMin ? (
    <Badge kind="good" title={`Latest value ${fmtAgo(ts, now)}`}>Live</Badge>
  ) : (
    <Badge kind="warning" title={`Latest value ${fmtAgo(ts, now)}; expected within ${maxAgeMin} min`}>Delayed</Badge>
  )
}

export function Card({ title, unit, right, children, foot }: { title: ReactNode; unit?: string; right?: ReactNode; children: ReactNode; foot?: ReactNode }) {
  return (
    <section className="card">
      <div className="card-head">
        <h2>
          {title} {unit && <span className="unit">· {unit}</span>}
        </h2>
        {right}
      </div>
      {children}
      {foot && <div className="card-foot">{foot}</div>}
    </section>
  )
}

export function ErrorNote({ error }: { error: string | null }) {
  if (!error) return null
  return <div className="notice error-text">Could not load: {error}</div>
}

export function EventRow({ e, compact }: { e: EventItem; compact?: boolean }) {
  const dur = (new Date(e.ts_end).getTime() - new Date(e.ts_start).getTime()) / 1000
  return (
    <li>
      <div className="row" style={{ justifyContent: 'space-between' }}>
        <Link to={`/events/${e.id}`} className="title">{e.title}</Link>
        <SeverityBadge severity={e.severity} />
      </div>
      <div className="meta">
        <span>{fmtDayTime(e.ts_start)}{dur > 0 ? ` → ${fmtWhen(e.ts_end)} (${fmtSpan(dur + 900)})` : ''}</span>
        {!compact && <span>· {e.series_name ?? e.series_id}</span>}
        {!compact && <span>· peak {fmtNum(e.peak_value, digitsFor(e.series_unit))}</span>}
      </div>
    </li>
  )
}

export function NewsRow({ n, showSummary = true }: { n: NewsItem; showSummary?: boolean }) {
  return (
    <li>
      {n.url ? (
        <a className="title" href={n.url} target="_blank" rel="noreferrer noopener">{n.title}</a>
      ) : (
        <span className="title">{n.title}</span>
      )}
      <div className="meta">
        <span>{n.source}</span>
        <span>· {n.published_at ? fmtDayTime(n.published_at) : 'no date'}</span>
        {n.language && <span>· {n.language.toUpperCase()}</span>}
      </div>
      {showSummary && n.summary && <div className="summary">{n.summary}</div>}
    </li>
  )
}
