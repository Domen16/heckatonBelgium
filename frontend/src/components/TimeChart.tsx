import { useEffect, useMemo, useRef, useState } from 'react'
import uPlot from 'uplot'
import 'uplot/dist/uPlot.min.css'
import type { SeriesData } from '../api'
import { axisTimeLabels, fmtCompact, fmtFull, fmtNum, TZ } from '../format'
import { cssVar, useThemeVersion, withAlpha } from '../theme'

export type ChartLine = {
  id: string
  label: string
  color: string
  data?: SeriesData
  dash?: boolean
  /** draw as steps (value holds for the whole interval), e.g. 15-minute prices */
  step?: boolean
}

type Props = {
  lines: ChartLine[]
  unit: string
  height?: number
  xMin?: number // epoch seconds
  xMax?: number
  highlight?: [number, number] | null
  /** 'alert' (default): the event colour; 'neutral': the accent, for a window that is not a fault */
  highlightTone?: 'alert' | 'neutral'
  nowLine?: boolean
  zeroLine?: boolean
  digits?: number
  emptyText?: string
  /** dashed horizontal reference lines, e.g. alert levels; kept in view */
  refLines?: { value: number; label?: string }[]
}

type Col = { line: number; kind: 'v' | 'lo' | 'hi' }

/** Insert a null after a jump much longer than the previous step, so real data gaps are not bridged. */
function withGaps(t: number[], cols: number[][]): [number[], (number | null)[][]] {
  const outT: number[] = []
  const outC: (number | null)[][] = cols.map(() => [])
  for (let i = 0; i < t.length; i++) {
    if (i > 0) {
      const d = t[i] - t[i - 1]
      const prev = i > 1 ? t[i - 1] - t[i - 2] : i + 1 < t.length ? t[i + 1] - t[i] : d
      if (d > 2.5 * prev && d > 2 * 60) {
        outT.push(t[i - 1] + prev)
        outC.forEach((c) => c.push(null))
      }
    }
    outT.push(t[i])
    cols.forEach((c, j) => outC[j].push(c[i]))
  }
  return [outT, outC]
}

function escapeHtml(s: string): string {
  return s.replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]!)
}

export default function TimeChart({ lines, unit, height = 240, xMin, xMax, highlight, highlightTone = 'alert', nowLine, zeroLine, digits = 0, emptyText, refLines }: Props) {
  const wrapRef = useRef<HTMLDivElement>(null)
  const plotRef = useRef<uPlot | null>(null)
  const tipRef = useRef<HTMLDivElement>(null)
  const [hidden, setHidden] = useState<Set<string>>(new Set())
  const theme = useThemeVersion()

  const prepared = useMemo(() => {
    const tables: uPlot.AlignedData[] = []
    const cols: Col[] = []
    let any = false
    lines.forEach((l, i) => {
      const d = l.data
      if (!d || d.t.length === 0) {
        tables.push([[], []] as unknown as uPlot.AlignedData)
        cols.push({ line: i, kind: 'v' })
        return
      }
      any = true
      const band = d.aggregated && d.lo && d.hi
      const [t, c] = withGaps(d.t, band ? [d.v, d.lo!, d.hi!] : [d.v])
      tables.push([t, ...c] as unknown as uPlot.AlignedData)
      cols.push({ line: i, kind: 'v' })
      if (band) cols.push({ line: i, kind: 'lo' }, { line: i, kind: 'hi' })
    })
    const data = any ? uPlot.join(tables) : null
    return { data, cols, any }
  }, [lines])

  const structureKey = JSON.stringify([
    lines.map((l) => [l.id, l.color, !!l.dash, !!l.step, !!l.data?.aggregated]),
    prepared.cols.length, prepared.any, height, theme, xMin === undefined, xMax === undefined, !!highlight, nowLine, zeroLine,
    (refLines ?? []).map((r) => [r.value, r.label]),
  ])

  // live refs for hooks
  const optsRef = useRef({ xMin, xMax, highlight, nowLine, zeroLine, lines, cols: prepared.cols, digits, unit, refLines })
  optsRef.current = { xMin, xMax, highlight, nowLine, zeroLine, lines, cols: prepared.cols, digits, unit, refLines }

  useEffect(() => {
    const el = wrapRef.current
    if (!el || !prepared.data) return
    const ink2 = cssVar('--ink-2')
    const grid = cssVar('--grid')
    const axis = cssVar('--axis')
    const ink = cssVar('--ink')
    const hl = highlightTone === 'neutral' ? cssVar('--accent-soft') : cssVar('--highlight')
    const stepped = uPlot.paths.stepped!({ align: 1 })

    const series: uPlot.Series[] = [{}]
    const bands: uPlot.Band[] = []
    prepared.cols.forEach((c, idx) => {
      const l = lines[c.line]
      if (c.kind === 'v') {
        const dense = (l.data?.t.length ?? 0) > 1500
        series.push({
          label: l.label,
          stroke: l.color,
          width: dense ? 1.5 : 2,
          dash: l.dash ? [6, 4] : undefined,
          points: { show: false },
          spanGaps: false,
          paths: l.step && !l.data?.aggregated ? stepped : undefined,
        })
      } else {
        series.push({ label: `${l.label} ${c.kind}`, stroke: 'transparent', width: 0, points: { show: false } })
        if (c.kind === 'hi') bands.push({ series: [idx + 1, idx], fill: withAlpha(l.color, 0.16) })
      }
    })

    const axisCommon = {
      stroke: ink2,
      grid: { stroke: grid, width: 1 },
      ticks: { stroke: grid, width: 1, size: 4 },
      font: '11px system-ui, -apple-system, sans-serif',
    }

    const opts: uPlot.Options = {
      width: el.clientWidth || 600,
      height,
      series,
      bands,
      legend: { show: false },
      cursor: { drag: { x: true, y: false, setScale: true }, points: { size: 7 } },
      tzDate: (ts) => uPlot.tzDate(new Date(ts * 1000), TZ),
      scales: {
        x: {
          time: true,
          range: (_u, min, max) => [optsRef.current.xMin ?? min, optsRef.current.xMax ?? max],
        },
        y: {
          range: (_u, min, max) => {
            if (min === null || max === null || !Number.isFinite(min)) return [0, 1]
            if (optsRef.current.zeroLine) {
              min = Math.min(min, 0)
              max = Math.max(max, 0)
            }
            for (const r of optsRef.current.refLines ?? []) {
              min = Math.min(min, r.value)
              max = Math.max(max, r.value)
            }
            const pad = (max - min) * 0.08 || Math.abs(max) * 0.1 || 1
            return [min - pad, max + pad]
          },
        },
      },
      axes: [
        { ...axisCommon, values: (_u, splits, _ai, _space, incr) => axisTimeLabels(splits, incr) },
        { ...axisCommon, size: 54, values: (_u, splits) => splits.map((v) => fmtCompact(v)) },
      ],
      hooks: {
        drawClear: [
          (u) => {
            const h = optsRef.current.highlight
            if (!h) return
            const x0 = u.valToPos(h[0], 'x', true)
            const x1 = u.valToPos(h[1], 'x', true)
            u.ctx.save()
            u.ctx.fillStyle = hl
            u.ctx.fillRect(x0, u.bbox.top, Math.max(x1 - x0, 3 * devicePixelRatio), u.bbox.height)
            u.ctx.restore()
          },
        ],
        draw: [
          (u) => {
            const ctx = u.ctx
            if (optsRef.current.zeroLine) {
              const y = u.valToPos(0, 'y', true)
              if (y >= u.bbox.top && y <= u.bbox.top + u.bbox.height) {
                ctx.save()
                ctx.strokeStyle = axis
                ctx.lineWidth = devicePixelRatio
                ctx.beginPath()
                ctx.moveTo(u.bbox.left, y)
                ctx.lineTo(u.bbox.left + u.bbox.width, y)
                ctx.stroke()
                ctx.restore()
              }
            }
            for (const r of optsRef.current.refLines ?? []) {
              const y = u.valToPos(r.value, 'y', true)
              if (y < u.bbox.top || y > u.bbox.top + u.bbox.height) continue
              ctx.save()
              ctx.strokeStyle = ink2
              ctx.lineWidth = devicePixelRatio
              ctx.setLineDash([4 * devicePixelRatio, 3 * devicePixelRatio])
              ctx.beginPath()
              ctx.moveTo(u.bbox.left, y)
              ctx.lineTo(u.bbox.left + u.bbox.width, y)
              ctx.stroke()
              if (r.label) {
                ctx.setLineDash([])
                ctx.font = `${11 * devicePixelRatio}px system-ui, sans-serif`
                ctx.textAlign = 'left' // uPlot leaves the axis alignment (right) on the context
                ctx.textBaseline = 'alphabetic'
                // Fit the label inside the plot: on a phone the plot can be narrower than the text.
                let label = r.label
                const room = u.bbox.width - 14 * devicePixelRatio
                while (label.length > 4 && ctx.measureText(label).width > room) label = label.slice(0, -2).trimEnd() + '…'
                const w = ctx.measureText(label).width
                const x = u.bbox.left + 6 * devicePixelRatio // left: the newest data, where the change is, sits on the right
                ctx.fillStyle = cssVar('--surface')
                ctx.fillRect(x - 4 * devicePixelRatio, y - 14 * devicePixelRatio, w + 8 * devicePixelRatio, 13 * devicePixelRatio)
                ctx.fillStyle = ink2
                ctx.fillText(label, x, y - 4 * devicePixelRatio)
              }
              ctx.restore()
            }
            if (optsRef.current.nowLine) {
              const x = u.valToPos(Date.now() / 1000, 'x', true)
              if (x >= u.bbox.left && x <= u.bbox.left + u.bbox.width) {
                ctx.save()
                ctx.strokeStyle = ink
                ctx.globalAlpha = 0.55
                ctx.setLineDash([3 * devicePixelRatio, 3 * devicePixelRatio])
                ctx.lineWidth = devicePixelRatio
                ctx.beginPath()
                ctx.moveTo(x, u.bbox.top)
                ctx.lineTo(x, u.bbox.top + u.bbox.height)
                ctx.stroke()
                ctx.setLineDash([])
                ctx.globalAlpha = 0.8
                ctx.fillStyle = ink
                ctx.font = `${11 * devicePixelRatio}px system-ui, sans-serif`
                ctx.textAlign = 'left'
                ctx.textBaseline = 'alphabetic'
                ctx.fillText('now', x + 4 * devicePixelRatio, u.bbox.top + 12 * devicePixelRatio)
                ctx.restore()
              }
            }
          },
        ],
        setCursor: [
          (u) => {
            const tip = tipRef.current
            if (!tip) return
            const { idx, left, top } = u.cursor
            if (idx == null || left == null || left < 0 || top == null || top < 0) {
              tip.style.display = 'none'
              return
            }
            const o = optsRef.current
            const x = u.data[0][idx]
            const rows: string[] = []
            o.cols.forEach((c, ci) => {
              if (c.kind !== 'v') return
              const l = o.lines[c.line]
              if (!u.series[ci + 1].show) return
              // value at or before the cursor (series can have different resolutions)
              const col = u.data[ci + 1]
              let j = idx
              while (j >= 0 && col[j] === undefined && idx - j < 400) j--
              const v = j >= 0 ? col[j] : null
              let rng = ''
              const next = o.cols[ci + 1]
              if (next && next.kind === 'lo' && next.line === c.line && j >= 0) {
                const lo = u.data[ci + 2][j]
                const hi = u.data[ci + 3][j]
                if (lo != null && hi != null && lo !== hi) rng = ` <span class="rng">(${fmtNum(lo, o.digits)} – ${fmtNum(hi, o.digits)})</span>`
              }
              const sw = `<span class="swatch${l.dash ? ' dash' : ''}" style="border-color:${l.color}"></span>`
              rows.push(`<div class="r">${sw}<span class="l">${escapeHtml(l.label)}</span><span class="v">${v == null ? '–' : fmtNum(v, o.digits)}${rng}</span></div>`)
            })
            tip.innerHTML = `<div class="t">${fmtFull(x)} · ${escapeHtml(o.unit)}</div>${rows.join('')}`
            tip.style.display = 'block'
            const w = tip.offsetWidth
            const plotLeft = u.over.offsetLeft
            let px = plotLeft + left + 14
            if (px + w > u.root.clientWidth) px = plotLeft + left - w - 14
            tip.style.left = `${Math.max(0, px)}px`
            tip.style.top = `${Math.max(0, u.over.offsetTop + top - 10)}px`
          },
        ],
      },
    }

    const u = new uPlot(opts, prepared.data, el)
    plotRef.current = u
    const leave = () => { if (tipRef.current) tipRef.current.style.display = 'none' }
    u.over.addEventListener('mouseleave', leave)
    const ro = new ResizeObserver(() => {
      const w = el.clientWidth
      if (w > 0 && Math.abs(w - u.width) > 1) u.setSize({ width: w, height })
    })
    ro.observe(el)
    return () => {
      ro.disconnect()
      u.over.removeEventListener('mouseleave', leave)
      u.destroy()
      plotRef.current = null
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [structureKey])

  // same structure, new data: update in place
  useEffect(() => {
    const u = plotRef.current
    if (u && prepared.data) u.setData(prepared.data)
  }, [prepared])

  // legend toggles
  useEffect(() => {
    const u = plotRef.current
    if (!u) return
    prepared.cols.forEach((c, ci) => {
      const show = !hidden.has(lines[c.line].id)
      if (u.series[ci + 1].show !== show) u.setSeries(ci + 1, { show })
    })
  }, [hidden, prepared, lines])

  const latest = (l: ChartLine) => {
    const v = l.data?.v
    if (!v || !v.length) return null
    const now = Date.now() / 1000
    const t = l.data!.t
    for (let i = t.length - 1; i >= 0; i--) if (t[i] <= now && v[i] != null) return v[i]
    return null
  }

  return (
    <div>
      <div className="legend" role="list">
        {lines.map((l) => {
          const off = hidden.has(l.id)
          const lv = latest(l)
          return (
            <button
              key={l.id}
              role="listitem"
              className={off ? 'off' : ''}
              title={off ? 'Show series' : 'Hide series'}
              onClick={() => setHidden((h) => { const n = new Set(h); if (n.has(l.id)) n.delete(l.id); else n.add(l.id); return n })}
            >
              <span className={`swatch${l.dash ? ' dash' : ''}`} style={{ borderColor: l.color }} />
              {l.label}
              {lv !== null && <span className="val">{fmtNum(lv, digits)}</span>}
              {!l.data?.t.length && <span className="val">no data yet</span>}
            </button>
          )
        })}
      </div>
      <div className="chart-wrap">
        {prepared.any ? (
          <div ref={wrapRef} style={{ height }} />
        ) : (
          <div className="chart-empty" style={{ height }}>{emptyText ?? 'No data in this range yet'}</div>
        )}
        <div ref={tipRef} className="chart-tip" />
      </div>
    </div>
  )
}
