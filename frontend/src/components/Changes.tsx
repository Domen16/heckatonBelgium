/* Changes found by the detectors: icon, rarity, chart and context. Used by the inbox, Home and the admin page.
   A change says what moved and how rare that is in the graph's own history; "Ask why" hands it to the chat agent. */
import { useState } from 'react'
import { useNavigate, Link } from 'react-router-dom'
import {
  Activity, ArrowDownToLine, ArrowUpFromLine, ChartColumn, ChevronsDown, ChevronsUp, Clock3, Combine, Factory, Flame, Link2, MoveDownRight,
  MoveUpRight, Newspaper, Repeat, Scale, Sparkles, TrendingDown, TrendingUp, Unlink, Waves, type LucideIcon,
} from 'lucide-react'
import type { Alert, BarChartSpec, DetectorId, Finding, FindingChart, FindingRef, ProfileChartSpec } from '../api'
import { digitsFor, fmtDate, fmtDayTimeY, fmtNum } from '../format'
import { useProfile } from '../profile'
import { cssVar, slotColor, useThemeVersion } from '../theme'
import Analysis from './Analysis'
import { BarFig, ProfileFig } from './chat/Charts'
import TimeChart from './TimeChart'

export const DETECTOR_LABEL: Record<DetectorId, string> = {
  shift: 'Level shift', volatility: 'Wider swings', trend: 'Steady trend', shape: 'Unusual daily pattern',
  record: 'Long-time high or low', decouple: 'Usual link broke',
  cycle: 'Daily cycle changed', step: 'Lasting step', distribution: 'Different spread of values', band: 'Outside the usual range',
  extremes: 'More extreme hours', persistence: 'Persistence changed', fundamentals: 'Apart from fundamentals',
  convergence: 'Price coupling changed', joint: 'Unusual combination',
}

export const DETECTOR_TEXT: Record<DetectorId, string> = {
  shift: 'The average of the last 3 days against the 4 weeks before.',
  volatility: 'Hour-to-hour swings of the last 3 days against the 4 weeks before.',
  trend: 'A steady rise or fall over 14 days, with most pairs of days agreeing.',
  shape: "One day's pattern over the hours against the same kind of day in the 4 weeks before.",
  record: 'The highest or lowest hourly value in N days.',
  decouple: 'Two graphs that move together over 90 days stopped doing so over the last 3 days.',
  cycle: "The swing between the average day's highest and lowest hour, last 7 days against the 4 weeks before.",
  step: 'A step in the daily average that has held for 4 to 14 days (change-point test over 3 weeks).',
  distribution: 'Hourly values of the last 7 days against the 4 weeks before (Wasserstein distance between distributions).',
  band: 'One day against the same hours of the week over the 8 weeks before.',
  extremes: 'Hours beyond the 2.5% tails of the year before, counted over the last 7 days.',
  persistence: "How much an hour's deviation carries into the next (autocorrelation), last 7 days against the 4 weeks before.",
  fundamentals: "A day-ahead price against what residual load and neighbours' nuclear and wind output explain (regression).",
  convergence: 'Share of hours with the same day-ahead price in Belgium and a neighbour, last 7 days against the 4 weeks before.',
  joint: "Several graphs of one field together on one day (Mahalanobis distance) against the 90 days before.",
}

/** Display order: the first six, then the newer techniques. */
export const DETECTOR_ORDER: DetectorId[] = ['shift', 'record', 'trend', 'volatility', 'shape', 'decouple', 'step', 'band',
  'distribution', 'extremes', 'cycle', 'persistence', 'fundamentals', 'convergence', 'joint']

export function detectorIcon(d: DetectorId | null | undefined, direction = 1): LucideIcon {
  switch (d) {
    case 'shift': return direction < 0 ? ArrowDownToLine : ArrowUpFromLine
    case 'trend': return direction < 0 ? TrendingDown : TrendingUp
    case 'volatility': return Activity
    case 'shape': return Clock3
    case 'record': return direction < 0 ? ChevronsDown : ChevronsUp
    case 'decouple': return Unlink
    case 'cycle': return Repeat
    case 'step': return direction < 0 ? MoveDownRight : MoveUpRight
    case 'distribution': return ChartColumn
    case 'band': return Waves
    case 'extremes': return Flame
    case 'persistence': return Link2
    case 'fundamentals': return Scale
    case 'convergence': return Combine
    case 'joint': return Combine
    default: return Activity
  }
}

function niceDays(n: number): number {
  for (const [step, below] of [[1, 20], [5, 60], [10, 180], [30, Infinity]] as const) {
    if (n < below) return Math.max(1, Math.round(n / step) * step)
  }
  return Math.round(n)
}

/** "About 1 in 45 days": how rare the change is in the graph's own history. */
export function rarityText(every: number, beyond?: boolean | null, history?: number | null): string {
  if (beyond) return `Not seen in ${history ?? Math.round(every)} days`
  if (every >= 365) return 'Rarer than once a year'
  return `About 1 in ${niceDays(every)} days`
}

export function Rarity({ every, beyond, history }: { every: number; beyond?: boolean | null; history?: number | null }) {
  const level = beyond || every >= 90 ? 3 : every >= 30 ? 2 : 1
  return (
    <span className="rarity" data-level={level}
      title="How rare this change is in the graph's own last 13 months. Calibrated: across all graphs, changes marked 'about 1 in 30 days' fired about once in 30 days or less.">
      <span className="bars" aria-hidden><i /><i /><i /></span>{rarityText(every, beyond, history)}
    </span>
  )
}

export function daySpan(from?: string | null, to?: string | null): string {
  if (!from) return ''
  if (!to || to === from) return fmtDate(from)
  return `${fmtDate(from)} to ${fmtDate(to)}`
}

/** The chart stored with a finding: values over the days around the change, or the day's pattern against the usual one. */
export function FindingChartView({ chart, height = 190 }: { chart: FindingChart; height?: number }) {
  useThemeVersion()
  const digits = chart.unit === 'r' ? 2 : digitsFor(chart.unit)
  if (chart.type === 'profile') {
    const spec: ProfileChartSpec = {
      kind: 'profile', n: 0, title: chart.lines.map((l) => l.label).join(' vs '), cite: '', window: ['', ''], unit: chart.unit, band: 'p10 to p90',
      series: chart.lines.map((l, i) => ({ id: String(i), label: l.label, v: l.v, lo: l.lo ?? l.v.map(() => null), hi: l.hi ?? l.v.map(() => null) })),
    }
    return <ProfileFig c={spec} height={height} />
  }
  if (chart.type === 'bars') {
    const spec: BarChartSpec = {
      kind: 'bar', n: 0, title: chart.series.map((l) => l.label).join(' vs '), cite: '', window: ['', ''], unit: chart.unit,
      agg: '', group_by: '', categories: chart.categories, series: chart.series.map((l, i) => ({ id: String(i), label: l.label, v: l.v })),
    }
    return <BarFig c={spec} height={height} />
  }
  const lines = chart.lines.map((l, i) => ({
    id: String(i), label: l.label, dash: l.dash, color: l.dash ? cssVar('--ink-2') : slotColor(i + 1),
    data: { t: l.t, v: l.v, lo: null, hi: null, aggregated: false },
  }))
  const neg = chart.lines.some((l) => l.v.some((v) => v < 0))
  return <TimeChart lines={lines} unit={chart.unit === 'r' ? 'r' : chart.unit} height={height} digits={digits} zeroLine={neg}
    highlight={chart.highlight} highlightTone="neutral" refLines={chart.ref.map((r) => ({ value: r.value, label: r.label }))} />
}

function RefRow({ f }: { f: FindingRef }) {
  const Icon = detectorIcon(f.detector)
  return (
    <li><Icon className="ri" aria-hidden /><span className="rt">{f.title}</span><Rarity every={f.every_days} beyond={f.beyond} /></li>
  )
}

export function askWhy(title: string): string {
  return `Why did this change happen? “${title}”. Check what else changed on the same days (connected graphs, forecast errors), ` +
    'look for news from those days, and show a chart. Keep what the data show apart from possible causes.'
}

export function explorerFor(ids: (string | null | undefined)[], from?: string | null, to?: string | null): string {
  const s = from ? new Date(new Date(from).getTime() - 7 * 86400000).toISOString() : ''
  const e = to ? new Date(new Date(to).getTime() + 2 * 86400000).toISOString() : ''
  return `/explore?ids=${encodeURIComponent(ids.filter(Boolean).join(','))}&range=custom&from=${encodeURIComponent(s)}&to=${encodeURIComponent(e)}`
}

/** Chart, grouped changes, what changed at the same time, news, and actions. */
export function ChangeDetails({ a }: { a: Alert }) {
  const nav = useNavigate()
  const { id: profileId } = useProfile()
  const [all, setAll] = useState(false)
  const group = (a.group ?? []).filter((g) => g.id !== a.finding_id).sort((x, y) => y.every_days - x.every_days)
  const same = a.context?.same_time ?? []
  const news = a.context?.news ?? []
  const outages = a.context?.outages ?? []
  return (
    <div className="change-body">
      {a.chart && <div className="change-chart"><FindingChartView chart={a.chart} /></div>}
      {a.detail && <p className="change-detail">{a.detail}</p>}
      {group.length > 0 && (
        <div className="change-sec">
          <h4>Part of the same story ({group.length})</h4>
          <ul className="ref-list">{(all ? group : group.slice(0, 6)).map((g) => <RefRow key={g.id} f={g} />)}</ul>
          {group.length > 6 && <button className="btn tiny ghost" style={{ marginTop: 4 }} onClick={() => setAll(!all)}>{all ? 'Show fewer' : `Show ${group.length - 6} more`}</button>}
        </div>
      )}
      {same.length > 0 && (
        <div className="change-sec"><h4>At the same time on connected graphs</h4><ul className="ref-list">{same.map((g) => <RefRow key={g.id} f={g} />)}</ul></div>
      )}
      {outages.length > 0 && (
        <div className="change-sec">
          <h4>Power plants unavailable in those days</h4>
          <ul className="ref-list">
            {outages.map((o) => (
              <li key={o.id}><Factory className="ri" aria-hidden />
                <span className="rt"><b>{o.unit ?? o.plant}</b> ({o.zone_label}, {o.fuel}): {fmtNum(o.unavailable_mw)} MW, {o.kind === 'forced' ? 'unplanned' : 'planned'}
                  <span className="muted"> · {fmtDayTimeY(o.start)} to {fmtDayTimeY(o.end)}</span></span>
              </li>
            ))}
          </ul>
          <Link className="small" to="/outages">All outages</Link>
        </div>
      )}
      {profileId && <Analysis profileId={profileId} alert={a} />}
      {news.length > 0 && (
        <div className="change-sec">
          <h4>News from those days</h4>
          <ul className="ref-list">
            {news.map((n) => (
              <li key={n.id}><Newspaper className="ri" aria-hidden />
                <span className="rt">{n.url ? <a href={n.url} target="_blank" rel="noreferrer noopener">{n.title}</a> : n.title}
                  <span className="muted"> · {n.source}{n.published_at ? `, ${fmtDate(n.published_at)}` : ''}</span></span>
              </li>
            ))}
          </ul>
        </div>
      )}
      <div className="change-actions">
        <button className="btn primary tiny" onClick={() => nav('/ask', { state: { q: askWhy(a.title) } })}><Sparkles /> Ask why</button>
        <Link className="btn tiny" to={explorerFor([a.series_id, a.minus_series], a.day_from ?? a.ts_start, a.day_to ?? a.ts_end)}>Open in Explorer</Link>
        <span className="small muted">Co-movement is not cause. The chat checks sources before suggesting one.</span>
      </div>
    </div>
  )
}

/** A finding as a row on the admin page. */
export function FindingSummary({ f }: { f: Finding }) {
  const Icon = detectorIcon(f.detector, f.direction)
  return (
    <>
      <span className="ico"><Icon /></span>
      <div className="body">
        <div className="title">{f.title}</div>
        <div className="meta"><span>{DETECTOR_LABEL[f.detector]}</span><span>· {daySpan(f.day_from, f.day_to)}</span><Rarity every={f.every_days} beyond={f.beyond} history={f.history_days} /></div>
      </div>
    </>
  )
}
