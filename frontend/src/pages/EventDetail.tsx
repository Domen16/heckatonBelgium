import { useMemo, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { api } from '../api'
import TimeChart, { type ChartLine } from '../components/TimeChart'
import { BriefingView } from '../components/ai'
import { Card, ErrorNote, QualityBadge, SeverityBadge } from '../components/ui'
import { digitsFor, fmtFull, fmtNum, fmtSpan } from '../format'
import { usePoll } from '../hooks'
import { slotColor, useThemeVersion } from '../theme'

const PAD_H = 12

export default function EventDetail() {
  const { id } = useParams()
  const theme = useThemeVersion()
  const ev = usePoll((s) => api.event(id!, s), [id])
  const e = ev.data?.event
  const compare = ev.data?.compare_to

  const win = useMemo(() => {
    if (!e) return null
    return [new Date(new Date(e.ts_start).getTime() - PAD_H * 3600e3), new Date(new Date(e.ts_end).getTime() + PAD_H * 3600e3)] as const
  }, [e])
  const ids = e ? [e.series_id, ...(compare ? [compare] : [])] : []
  const obs = usePoll(
    (s) => (win ? api.observations(ids, win[0], win[1], 3000, s) : Promise.resolve(undefined)),
    [e?.id, win?.[0].getTime()],
  )
  const catalog = usePoll((s) => api.series(s), [])
  const brief = usePoll((s) => api.briefing(id!, s), [id])
  const [written, setWritten] = useState<Awaited<ReturnType<typeof api.writeBriefing>> | null>(null)
  const [writing, setWriting] = useState(false)
  const [writeError, setWriteError] = useState<string | null>(null)
  const write = async () => {
    setWriting(true)
    setWriteError(null)
    try {
      setWritten(await api.writeBriefing(id!))
    } catch (err) {
      setWriteError(err instanceof Error ? err.message : String(err))
    } finally {
      setWriting(false)
    }
  }
  const b = written?.briefing.event_id === Number(id) ? written.briefing : brief.data?.briefing
  const name = (sid: string) => catalog.data?.series.find((x) => x.id === sid)?.name ?? sid

  if (ev.error) return <ErrorNote error={ev.error} />
  if (!e || !win) return <div className="muted">Loading…</div>

  const unit = e.series_unit ?? ''
  const digits = digitsFor(unit)
  const lines: ChartLine[] = ids.map((sid, i) => ({
    id: sid, label: name(sid), color: slotColor(i + 1), dash: i > 0, data: obs.data?.series[sid], step: unit.includes('€'),
  }))
  const dur = (new Date(e.ts_end).getTime() - new Date(e.ts_start).getTime()) / 1000
  const explore = `/explore?ids=${ids.join(',')}&range=custom&from=${win[0].toISOString()}&to=${win[1].toISOString()}`

  return (
    <>
      <div className="page-head">
        <div>
          <div className="small"><Link to="/events">← All events</Link></div>
          <h1 style={{ marginTop: 6 }}>{e.title}</h1>
          <div className="row" style={{ marginTop: 6 }}>
            <SeverityBadge severity={e.severity} />
            <QualityBadge quality={e.peak_quality} />
            <span className="muted small">{fmtFull(e.ts_start)} → {fmtFull(e.ts_end)} · {fmtSpan(dur + 900)}</span>
          </div>
        </div>
        <Link className="btn" to={explore}>Open in Explorer</Link>
      </div>

      <div className="grid two">
        <Card title={name(e.series_id)} unit={unit}
          foot={<>Shaded: the event. Source: {e.series_source_url ? <a href={e.series_source_url} target="_blank" rel="noreferrer">{e.series_source}</a> : e.series_source} · {e.series_license}</>}>
          <TimeChart key={theme} lines={lines} unit={unit} digits={digits} height={300} zeroLine
            xMin={win[0].getTime() / 1000} xMax={win[1].getTime() / 1000}
            highlight={[new Date(e.ts_start).getTime() / 1000, new Date(e.ts_end).getTime() / 1000 + 900]} />
        </Card>
        <Card title="What triggered it">
          <dl className="kv">
            <dt>Rule</dt><dd className="mono">{e.rule}</dd>
            <dt>Series</dt><dd className="mono">{e.series_id}{compare ? ` − ${compare}` : ''}</dd>
            <dt>Threshold</dt><dd>{fmtNum(e.threshold, digits)} {e.rule === 'fcr_price_jump' ? '× 30-day median' : unit}</dd>
            <dt>Peak</dt><dd>{fmtNum(e.peak_value, e.rule === 'fcr_price_jump' ? 1 : digits)} at {fmtFull(e.peak_ts)}</dd>
            <dt>Intervals flagged</dt><dd>{e.n_points}</dd>
          </dl>
          {e.detail && <p className="small muted">{e.detail}</p>}
        </Card>
      </div>

      <div style={{ marginTop: 16 }}>
        <ErrorNote error={brief.error || writeError} />
        {b ? <BriefingView b={b} llmReady={!!(written?.llm ?? brief.data?.llm)?.provider} onWrite={write} writing={writing} />
          : !brief.error && <div className="muted small">Running the analysts…</div>}
      </div>
    </>
  )
}
