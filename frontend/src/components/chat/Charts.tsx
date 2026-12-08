/* Charts drawn by the assistant's make_chart tool. Every chart is built from database rows the server returned.
   Rules (dataviz): one y-axis, categorical colours in fixed slot order, 2px lines, bars at most 24px wide with a 4px
   rounded data end, hairline grid, legend for 2+ series, tooltip on hover, text in text colours, a table view. */
import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { Table2 } from 'lucide-react'
import type { BarChartSpec, ChartSpec, HistogramChartSpec, LineChartSpec, ProfileChartSpec, ScatterChartSpec } from '../../api'
import { digitsFor, fmtCompact, fmtDate, fmtDayTime, fmtNum } from '../../format'
import { slotColor, useThemeVersion } from '../../theme'
import TimeChart from '../TimeChart'
import { CiteMarks } from './Cite'

const H = 240
const M = { top: 10, right: 14, bottom: 30, left: 52 }

function useWidth(): [React.RefObject<HTMLDivElement | null>, number] {
  const ref = useRef<HTMLDivElement>(null)
  const [w, setW] = useState(600)
  useEffect(() => {
    const el = ref.current
    if (!el) return
    const ro = new ResizeObserver(() => setW(el.clientWidth || 600))
    ro.observe(el)
    setW(el.clientWidth || 600)
    return () => ro.disconnect()
  }, [])
  return [ref, w]
}

/** 'Nice' axis ticks (1, 2, 5 × 10^n). */
export function niceTicks(min: number, max: number, count = 5): number[] {
  if (!Number.isFinite(min) || !Number.isFinite(max)) return [0, 1]
  if (min === max) { if (min === 0) max = 1; else { min -= Math.abs(min) * 0.1 || 1; max += Math.abs(max) * 0.1 || 1 } }
  const raw = (max - min) / count
  const mag = 10 ** Math.floor(Math.log10(raw))
  const step = [1, 2, 5, 10].map((m) => m * mag).find((s) => s >= raw) ?? 10 * mag
  // The ticks enclose the data: the axis runs from the first to the last tick.
  const out: number[] = []
  const end = Math.ceil(max / step - 1e-9) * step
  for (let v = Math.floor(min / step + 1e-9) * step; v <= end + step * 1e-9; v += step) out.push(Math.abs(v) < step * 1e-9 ? 0 : v)
  return out
}

const lin = (d0: number, d1: number, r0: number, r1: number) => (v: number) => r0 + ((v - d0) / (d1 - d0 || 1)) * (r1 - r0)

function extent(vals: (number | null | undefined)[], withZero = false): [number, number] {
  const v = vals.filter((x): x is number => x !== null && x !== undefined && Number.isFinite(x))
  let lo = v.length ? Math.min(...v) : 0
  let hi = v.length ? Math.max(...v) : 1
  if (withZero) { lo = Math.min(lo, 0); hi = Math.max(hi, 0) }
  const pad = (hi - lo) * 0.02 || Math.abs(hi) * 0.1 || 1
  // Padding never pushes the axis across zero when the data stay on one side of it.
  return [lo >= 0 && lo - pad < 0 ? 0 : lo - pad, hi <= 0 && hi + pad > 0 ? 0 : hi + pad]
}

function YGrid({ ticks, y, w, digits }: { ticks: number[]; y: (v: number) => number; w: number; digits?: number }) {
  return (
    <g>
      <g className="grid">{ticks.map((t) => <line key={t} x1={M.left} x2={w - M.right} y1={y(t)} y2={y(t)} />)}</g>
      {ticks.map((t) => <text key={t} x={M.left - 8} y={y(t) + 3.5} textAnchor="end">{digits !== undefined && Math.abs(t) < 1000 ? fmtNum(t, Number.isInteger(t) ? 0 : digits) : fmtCompact(t)}</text>)}
      {ticks.includes(0) && <g className="axis"><line x1={M.left} x2={w - M.right} y1={y(0)} y2={y(0)} /></g>}
    </g>
  )
}

/** A bar with a 4px rounded data end; the baseline end stays square. */
function barPath(x: number, w: number, y0: number, y1: number): string {
  const h = Math.abs(y1 - y0)
  const r = Math.min(4, w / 2, h)
  if (y1 <= y0) { // positive: grows up, round the top
    return `M${x},${y0}V${y1 + r}Q${x},${y1} ${x + r},${y1}H${x + w - r}Q${x + w},${y1} ${x + w},${y1 + r}V${y0}Z`
  }
  return `M${x},${y0}V${y1 - r}Q${x},${y1} ${x + r},${y1}H${x + w - r}Q${x + w},${y1} ${x + w},${y1 - r}V${y0}Z`
}

type Tip = { x: number; y: number; i?: number; body: ReactNode } | null
function Tooltip({ tip, w }: { tip: Tip; w: number }) {
  if (!tip) return null
  const left = Math.min(Math.max(tip.x + 14, 0), w - 200)
  return <div className="chart-tip show" style={{ left: tip.x > w * 0.6 ? Math.max(0, tip.x - 214) : left, top: Math.max(0, tip.y - 10) }}>{tip.body}</div>
}

function Legend({ items }: { items: { label: string; color: string; kind?: 'line' | 'box' }[] }) {
  if (items.length < 2) return null
  return (
    <div className="legend">
      {items.map((i) => <span key={i.label} className="item"><span className={`swatch ${i.kind === 'box' ? 'box' : ''}`} style={i.kind === 'box' ? { background: i.color } : { borderColor: i.color }} />{i.label}</span>)}
    </div>
  )
}

/* ------------------------------------------------------------------ bar */
export function BarFig({ c, height = H }: { c: BarChartSpec; height?: number }) {
  const H = height
  const [ref, w] = useWidth()
  const [tip, setTip] = useState<Tip>(null)
  const colors = c.series.map((_, i) => slotColor(i + 1))
  const [lo, hi] = extent([...c.series.flatMap((s) => s.v), ...(c.reference_lines ?? [])], true)
  const ticks = niceTicks(lo, hi, 4)
  const y = lin(ticks[0] ?? lo, ticks[ticks.length - 1] ?? hi, H - M.bottom, M.top)
  const n = c.categories.length
  const plotW = w - M.left - M.right
  const group = plotW / Math.max(n, 1)
  const ns = c.series.length
  const bw = Math.max(2, Math.min(24, (group * 0.78 - (ns - 1) * 2) / ns))
  const longest = Math.max(...c.categories.map((x) => x.length), 2)
  const every = Math.max(1, Math.ceil((n * (longest * 6.2 + 14)) / plotW))
  const digits = c.unit === 'h' ? 1 : digitsFor(c.unit)
  const allZero = c.series.every((s) => s.v.every((v) => !v))
  return (
    <div ref={ref} className="chart-wrap" onMouseLeave={() => setTip(null)}>
      <Legend items={c.series.map((s, i) => ({ label: s.label, color: colors[i], kind: 'box' }))} />
      <svg className="xy" width={w} height={H} role="img" aria-label={c.title}>
        <YGrid ticks={ticks} y={y} w={w} digits={digits} />
        {c.categories.map((cat, i) => {
          const gx = M.left + i * group
          const x0 = gx + (group - (ns * bw + (ns - 1) * 2)) / 2
          return (
            <g key={cat}>
              {c.series.map((s, j) => {
                const v = s.v[i]
                if (v === null || v === undefined) return null
                return <path key={s.id} d={barPath(x0 + j * (bw + 2), bw, y(0), y(v))} fill={colors[j]} opacity={tip?.i !== undefined && tip.i !== i ? 0.55 : 1} />
              })}
              {i % every === 0 && <text x={gx + group / 2} y={H - M.bottom + 16} textAnchor="middle">{every > 1 && c.group_by === 'day' ? cat.replace(/^\w{3} /, '') : cat}</text>}
              <rect x={gx} y={M.top} width={group} height={H - M.top - M.bottom} fill="transparent"
                onMouseMove={(e) => {
                  const r = (e.currentTarget.ownerSVGElement as SVGSVGElement).getBoundingClientRect()
                  setTip({ x: e.clientX - r.left, y: e.clientY - r.top, i, body: (
                    <>
                      <div className="t">{cat}</div>
                      {c.series.map((s, j) => (
                        <div className="r" key={s.id}><span className="swatch box" style={{ background: colors[j] }} /><span className="l">{s.label}</span><span className="v">{fmtNum(s.v[i], digits)} {c.unit}</span></div>
                      ))}
                    </>) })
                }} />
            </g>
          )
        })}
        {(c.reference_lines ?? []).map((r) => (
          <line key={r} x1={M.left} x2={w - M.right} y1={y(r)} y2={y(r)} stroke="var(--ink-2)" strokeDasharray="4 3" strokeWidth={1} />
        ))}
        {allZero && <text x={(M.left + w - M.right) / 2} y={(M.top + H - M.bottom) / 2} textAnchor="middle" style={{ fill: 'var(--ink-2)', fontSize: 13 }}>
          {c.agg.startsWith('hours') ? `No ${c.agg} in this period` : 'All values are zero in this period'}</text>}
      </svg>
      <Tooltip tip={tip} w={w} />
    </div>
  )
}

/* ------------------------------------------------------------------ histogram */
function HistogramFig({ c }: { c: HistogramChartSpec }) {
  const [ref, w] = useWidth()
  const [tip, setTip] = useState<Tip>(null)
  const color = slotColor(1)
  const lo = c.edges[0]
  const hi = c.edges[c.edges.length - 1]
  const x = lin(lo, hi, M.left, w - M.right)
  const maxC = Math.max(...c.counts, 1)
  const ticks = niceTicks(0, maxC, 4)
  const y = lin(0, ticks[ticks.length - 1], H - M.bottom, M.top)
  const xt = niceTicks(lo, hi, Math.max(3, Math.floor((w - 80) / 90))).filter((t) => t >= lo && t <= hi)
  const digits = digitsFor(c.unit)
  const marks = [{ v: c.percentiles.p50, label: 'median' }, ...c.reference_lines.map((v) => ({ v, label: fmtNum(v, digits) }))]
  return (
    <div ref={ref} className="chart-wrap" onMouseLeave={() => setTip(null)}>
      <svg className="xy" width={w} height={H} role="img" aria-label={c.title}>
        <YGrid ticks={ticks} y={y} w={w} />
        {c.counts.map((n, i) => {
          const x0 = x(c.edges[i]) + 1
          const bw = Math.max(1, x(c.edges[i + 1]) - x(c.edges[i]) - 2)
          return (
            <g key={i}>
              {n > 0 && <path d={barPath(x0, bw, y(0), y(n))} fill={color} opacity={tip?.i === i ? 1 : 0.85} />}
              <rect x={x(c.edges[i])} y={M.top} width={Math.max(1, x(c.edges[i + 1]) - x(c.edges[i]))} height={H - M.top - M.bottom} fill="transparent"
                onMouseMove={(e) => {
                  const r = (e.currentTarget.ownerSVGElement as SVGSVGElement).getBoundingClientRect()
                  setTip({ x: e.clientX - r.left, y: e.clientY - r.top, i, body: (
                    <><div className="t">{fmtNum(c.edges[i], digits)} to {fmtNum(c.edges[i + 1], digits)} {c.unit}</div>
                      <div className="r"><span className="l">Values</span><span className="v">{fmtNum(n)}</span><span className="rng">({fmtNum((100 * n) / c.count, 1)}%)</span></div></>) })
                }} />
            </g>
          )
        })}
        {xt.map((t) => <text key={t} x={x(t)} y={H - M.bottom + 16} textAnchor="middle">{fmtCompact(t)}</text>)}
        {marks.filter((m) => m.v >= lo && m.v <= hi).map((m) => (
          <g key={m.label} className="ref">
            <line x1={x(m.v)} x2={x(m.v)} y1={M.top} y2={H - M.bottom} />
            <text x={x(m.v) + 4} y={M.top + 10}>{m.label}</text>
          </g>
        ))}
      </svg>
      <Tooltip tip={tip} w={w} />
    </div>
  )
}

/* ------------------------------------------------------------------ scatter */
function ScatterFig({ c }: { c: ScatterChartSpec }) {
  const [ref, w] = useWidth()
  const [hover, setHover] = useState<number | null>(null)
  const color = slotColor(1)
  const [x0, x1] = extent(c.points.map((p) => p[1]))
  const [y0, y1] = extent(c.points.map((p) => p[2]))
  const xt = niceTicks(x0, x1, Math.max(3, Math.floor((w - 80) / 90)))
  const yt = niceTicks(y0, y1, 4)
  const x = lin(xt[0], xt[xt.length - 1], M.left, w - M.right)
  const y = lin(yt[0], yt[yt.length - 1], H - M.bottom, M.top)
  const fx = [xt[0], xt[xt.length - 1]]
  const pts = useMemo(() => c.points.map((p) => [x(p[1]), y(p[2])]), [c.points, w]) // eslint-disable-line react-hooks/exhaustive-deps
  const onMove = (e: React.MouseEvent<SVGSVGElement>) => {
    const r = e.currentTarget.getBoundingClientRect()
    const mx = e.clientX - r.left
    const my = e.clientY - r.top
    let best = -1
    let bd = 24 * 24
    pts.forEach(([px, py], i) => { const d = (px - mx) ** 2 + (py - my) ** 2; if (d < bd) { bd = d; best = i } })
    setHover(best >= 0 ? best : null)
  }
  const hp = hover !== null ? c.points[hover] : null
  return (
    <div ref={ref} className="chart-wrap">
      <svg className="xy" width={w} height={H + 14} role="img" aria-label={c.title} onMouseMove={onMove} onMouseLeave={() => setHover(null)}>
        <g className="grid">{yt.map((t) => <line key={t} x1={M.left} x2={w - M.right} y1={y(t)} y2={y(t)} />)}</g>
        <g className="grid">{xt.map((t) => <line key={t} x1={x(t)} x2={x(t)} y1={M.top} y2={H - M.bottom} />)}</g>
        {yt.map((t) => <text key={t} x={M.left - 8} y={y(t) + 3.5} textAnchor="end">{fmtCompact(t)}</text>)}
        {xt.map((t) => <text key={t} x={x(t)} y={H - M.bottom + 16} textAnchor="middle">{fmtCompact(t)}</text>)}
        <text x={w - M.right} y={H + 8} textAnchor="end">{c.x.label} ({c.x.unit}) →</text>
        <text x={M.left + 4} y={M.top + 10}>↑ {c.y.label} ({c.y.unit})</text>
        <g fill={color} fillOpacity={0.42}>{pts.map(([px, py], i) => <circle key={i} cx={px} cy={py} r={3} />)}</g>
        <line x1={x(fx[0])} x2={x(fx[1])} y1={y(c.fit.intercept + c.fit.slope * fx[0])} y2={y(c.fit.intercept + c.fit.slope * fx[1])}
          stroke="var(--ink-2)" strokeWidth={2} clipPath="none" />
        {hp && <circle cx={pts[hover!][0]} cy={pts[hover!][1]} r={5} fill={color} stroke="var(--surface)" strokeWidth={2} />}
      </svg>
      {hp && (
        <div className="chart-tip show" style={{ left: Math.min(pts[hover!][0] + 12, w - 220), top: Math.max(0, pts[hover!][1] - 60) }}>
          <div className="t">{fmtDayTime(hp[0])} (hour average)</div>
          <div className="r"><span className="l">{c.x.label}</span><span className="v">{fmtNum(hp[1], digitsFor(c.x.unit))} {c.x.unit}</span></div>
          <div className="r"><span className="l">{c.y.label}</span><span className="v">{fmtNum(hp[2], digitsFor(c.y.unit))} {c.y.unit}</span></div>
        </div>
      )}
    </div>
  )
}

/* ------------------------------------------------------------------ hour-of-day profile */
export function ProfileFig({ c, height = H }: { c: ProfileChartSpec; height?: number }) {
  const [ref, w] = useWidth()
  const [hour, setHour] = useState<number | null>(null)
  const colors = c.series.map((_, i) => slotColor(i + 1))
  const [lo, hi] = extent(c.series.flatMap((s) => [...s.lo, ...s.hi, ...s.v]))
  const yt = niceTicks(lo, hi, 4)
  const y = lin(yt[0], yt[yt.length - 1], height - M.bottom, M.top)
  const x = lin(0, 23, M.left + 6, w - M.right - 6)
  const line = (v: (number | null)[]) => v.map((p, h) => (p === null ? '' : `${h && v[h - 1] !== null ? 'L' : 'M'}${x(h)},${y(p)}`)).join('')
  const band = (s: ProfileChartSpec['series'][number]) => {
    const hs = s.v.map((_, h) => h).filter((h) => s.lo[h] !== null && s.hi[h] !== null)
    if (hs.length < 2) return ''
    return `M${hs.map((h) => `${x(h)},${y(s.hi[h]!)}`).join('L')}L${[...hs].reverse().map((h) => `${x(h)},${y(s.lo[h]!)}`).join('L')}Z`
  }
  const digits = digitsFor(c.unit)
  return (
    <div ref={ref} className="chart-wrap">
      <Legend items={c.series.map((s, i) => ({ label: s.label, color: colors[i] }))} />
      <svg className="xy" width={w} height={height} role="img" aria-label={c.title}
        onMouseMove={(e) => { const r = e.currentTarget.getBoundingClientRect(); const h = Math.round(((e.clientX - r.left - x(0)) / (x(23) - x(0))) * 23); setHour(h >= 0 && h <= 23 ? h : null) }}
        onMouseLeave={() => setHour(null)}>
        <YGrid ticks={yt} y={y} w={w} digits={digits} />
        {c.series.map((s, i) => <path key={s.id + 'b'} d={band(s)} fill={colors[i]} fillOpacity={c.series.length > 1 ? 0.1 : 0.14} />)}
        {c.series.map((s, i) => <path key={s.id} d={line(s.v)} fill="none" stroke={colors[i]} strokeWidth={2} strokeLinejoin="round" />)}
        {[0, 3, 6, 9, 12, 15, 18, 21].map((h) => <text key={h} x={x(h)} y={height - M.bottom + 16} textAnchor="middle">{String(h).padStart(2, '0')}:00</text>)}
        {hour !== null && <line className="cross" x1={x(hour)} x2={x(hour)} y1={M.top} y2={height - M.bottom} />}
        {hour !== null && c.series.map((s, i) => s.v[hour] !== null && <circle key={s.id} cx={x(hour)} cy={y(s.v[hour]!)} r={4} fill={colors[i]} stroke="var(--surface)" strokeWidth={2} />)}
      </svg>
      {hour !== null && (
        <div className="chart-tip show" style={{ left: x(hour) > w * 0.6 ? x(hour) - 230 : x(hour) + 14, top: 20 }}>
          <div className="t">{String(hour).padStart(2, '0')}:00 to {String(hour).padStart(2, '0')}:59, Brussels</div>
          {c.series.map((s, i) => (
            <div className="r" key={s.id}><span className="swatch" style={{ borderColor: colors[i] }} /><span className="l">{s.label}</span>
              <span className="v">{fmtNum(s.v[hour], digits)}</span>{s.lo[hour] !== null && s.hi[hour] !== null && <span className="rng">({fmtNum(s.lo[hour], digits)} – {fmtNum(s.hi[hour], digits)})</span>}</div>
          ))}
        </div>
      )}
    </div>
  )
}

/* ------------------------------------------------------------------ time series */
function LineFig({ c }: { c: LineChartSpec }) {
  useThemeVersion()
  const lines = c.series.map((s, i) => ({ id: s.id, label: s.label, color: slotColor(i + 1), step: s.id.includes('price') && !s.aggregated,
    data: { t: s.t, v: s.v, lo: s.lo, hi: s.hi, aggregated: s.aggregated } }))
  const neg = c.series.some((s) => (s.lo ?? s.v).some((v) => v < 0))
  return <TimeChart lines={lines} unit={c.unit} digits={digitsFor(c.unit)} height={250} zeroLine={neg}
    refLines={c.reference_lines.map((v) => ({ value: v, label: fmtNum(v, digitsFor(c.unit)) }))} />
}

/* ------------------------------------------------------------------ table view */
function DataTable({ c }: { c: ChartSpec }) {
  let head: string[] = []
  let rows: (string | number)[][] = []
  const d = digitsFor(c.unit)
  if (c.kind === 'bar') { head = ['', ...c.series.map((s) => s.label)]; rows = c.categories.map((cat, i) => [cat, ...c.series.map((s) => fmtNum(s.v[i], c.unit === 'h' ? 2 : d))]) }
  if (c.kind === 'histogram') { head = [`From (${c.unit})`, `To (${c.unit})`, 'Values']; rows = c.counts.map((n, i) => [fmtNum(c.edges[i], d), fmtNum(c.edges[i + 1], d), n]) }
  if (c.kind === 'profile') { head = ['Hour', ...c.series.map((s) => s.label)]; rows = Array.from({ length: 24 }, (_, h) => [`${String(h).padStart(2, '0')}:00`, ...c.series.map((s) => fmtNum(s.v[h], d))]) }
  if (c.kind === 'scatter') { head = ['Hour', `${c.x.label} (${c.x.unit})`, `${c.y.label} (${c.y.unit})`]; rows = c.points.slice(0, 500).map((p) => [fmtDayTime(p[0]), fmtNum(p[1], digitsFor(c.x.unit)), fmtNum(p[2], digitsFor(c.y.unit))]) }
  if (c.kind === 'line') {
    head = ['Time', ...c.series.map((s) => s.label)]
    const ts = [...new Set(c.series.flatMap((s) => s.t))].sort((a, b) => a - b)
    const by = c.series.map((s) => new Map(s.t.map((t, i) => [t, s.v[i]])))
    rows = ts.slice(-500).map((t) => [fmtDayTime(t), ...by.map((m) => fmtNum(m.get(t), d))])
  }
  return (
    <div className="fig-table">
      <table className="data">
        <thead><tr>{head.map((h, i) => <th key={i} className={i ? 'num' : ''}>{h}</th>)}</tr></thead>
        <tbody>{rows.map((r, i) => <tr key={i}>{r.map((v, j) => <td key={j} className={j ? 'num' : 'nowrap'}>{v}</td>)}</tr>)}</tbody>
      </table>
    </div>
  )
}

function subtitle(c: ChartSpec): string {
  const span = `${fmtDate(c.window[0])} to ${fmtDate(c.window[1])}`
  switch (c.kind) {
    case 'line': return `${span} · ${c.unit}${c.bucket_minutes > 15 ? ` · ${c.bucket_minutes >= 60 ? c.bucket_minutes / 60 + '-hour' : c.bucket_minutes + '-minute'} averages, band = min to max` : ''}`
    case 'bar': return `${span} · ${c.agg} per ${c.group_by}${c.unit ? ` · ${c.unit}` : ''}`
    case 'scatter': return `${span} · hourly averages · ${c.count.toLocaleString('en-GB')} hours`
    case 'histogram': return `${span} · ${c.count.toLocaleString('en-GB')} values${c.clipped ? ' · extremes folded into the end bins' : ''}`
    case 'profile': return `${span} · average by hour of day (Brussels) · band = ${c.band}`
  }
}

export function ChartFigure({ c }: { c: ChartSpec }) {
  const [table, setTable] = useState(false)
  useThemeVersion()
  return (
    <figure className="figure" style={{ marginLeft: 0, marginRight: 0 }}>
      <div className="fig-head">
        <div>
          <div className="fig-title">{c.title}</div>
          <div className="fig-sub">{subtitle(c)}</div>
        </div>
        <button className={`icon-btn ${table ? 'on' : ''}`} title={table ? 'Show chart' : 'Show data as a table'} aria-pressed={table} onClick={() => setTable((t) => !t)}><Table2 /></button>
      </div>
      {c.kind === 'scatter' && (
        <div className="stat-line">
          <span>Pearson r <b>{fmtNum(c.fit.r, 2)}</b></span>
          <span>R² <b>{fmtNum(c.fit.r * c.fit.r, 2)}</b></span>
          <span>Slope <b>{fmtNum(c.fit.slope, Math.abs(c.fit.slope) < 1 ? 3 : 1)}</b> {c.y.unit} per {c.x.unit}</span>
        </div>
      )}
      {c.kind === 'histogram' && (
        <div className="stat-line">
          {(['p5', 'p50', 'p95'] as const).map((k) => <span key={k}>{k === 'p50' ? 'Median' : k === 'p5' ? '5th percentile' : '95th percentile'} <b>{fmtNum(c.percentiles[k], digitsFor(c.unit))}</b> {c.unit}</span>)}
        </div>
      )}
      {table ? <DataTable c={c} /> : (
        <>
          {c.kind === 'line' && <LineFig c={c} />}
          {c.kind === 'bar' && <BarFig c={c} />}
          {c.kind === 'scatter' && <ScatterFig c={c} />}
          {c.kind === 'histogram' && <HistogramFig c={c} />}
          {c.kind === 'profile' && <ProfileFig c={c} />}
        </>
      )}
      <div className="fig-foot">
        <span>Source <CiteMarks text={c.cite} /></span>
        {c.kind === 'scatter' && <span>Line: least-squares fit. Correlation is not causation.</span>}
      </div>
    </figure>
  )
}
