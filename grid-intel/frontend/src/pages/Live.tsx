import { useMemo } from 'react'
import { Link } from 'react-router-dom'
import { api, type Latest, type ObservationsResp } from '../api'
import TimeChart, { type ChartLine } from '../components/TimeChart'
import { Card, ErrorNote, EventRow, FreshBadge, NewsRow, QualityBadge } from '../components/ui'
import { fmtNum, fmtWhen } from '../format'
import { useNow, usePoll } from '../hooks'
import { slotColor, useThemeVersion } from '../theme'

type LineSpec = { id: string; label: string; slot: number; dash?: boolean; step?: boolean }
type ChartSpec = { key: string; title: string; unit: string; digits: number; back: number; ahead: number; zero?: boolean; lines: LineSpec[]; foot: string }

const ELIA = 'Elia Open Data'
const EC = 'Energy-Charts (CC BY 4.0, Bundesnetzagentur | SMARD.de)'

const CHARTS: ChartSpec[] = [
  {
    key: 'prices', title: 'Imbalance price vs day-ahead price', unit: '€/MWh', digits: 2, back: 24, ahead: 12, zero: true,
    lines: [
      { id: 'be.imbalance.price', label: 'Imbalance price', slot: 1, step: true },
      { id: 'be.price.da', label: 'Day-ahead price', slot: 2, step: true, dash: true },
    ],
    foot: `${ELIA} ods162 (live) / ods134 · ${EC}. Live imbalance prices are provisional.`,
  },
  {
    key: 'si', title: 'System imbalance', unit: 'MW', digits: 0, back: 24, ahead: 1, zero: true,
    lines: [
      { id: 'be.imbalance.si_1m', label: '1-minute', slot: 1 },
      { id: 'be.imbalance.si', label: '15-minute', slot: 2, step: true },
    ],
    foot: `Positive = system long (surplus), negative = short (deficit). ${ELIA} ods169 / ods162.`,
  },
  {
    key: 'load', title: 'Total load', unit: 'MW', digits: 0, back: 24, ahead: 12,
    lines: [
      { id: 'be.load.measured', label: 'Measured', slot: 1 },
      { id: 'be.load.forecast', label: 'Most recent forecast', slot: 2, dash: true },
      { id: 'be.load.forecast_da', label: 'Day-ahead forecast', slot: 3, dash: true },
    ],
    foot: `${ELIA} ods002 (live) / ods001.`,
  },
  {
    key: 'wind', title: 'Wind generation', unit: 'MW', digits: 0, back: 24, ahead: 12,
    lines: [
      { id: 'be.wind.measured', label: 'Measured', slot: 1 },
      { id: 'be.wind.forecast', label: 'Most recent forecast', slot: 2, dash: true },
      { id: 'be.wind.forecast_da', label: 'Day-ahead forecast', slot: 3, dash: true },
    ],
    foot: `Offshore + onshore, all regions. ${ELIA} ods086 (live) / ods031.`,
  },
  {
    key: 'solar', title: 'Solar generation', unit: 'MW', digits: 0, back: 24, ahead: 12,
    lines: [
      { id: 'be.solar.measured', label: 'Measured (upscaled)', slot: 1 },
      { id: 'be.solar.forecast', label: 'Most recent forecast', slot: 2, dash: true },
      { id: 'be.solar.forecast_da', label: 'Day-ahead forecast', slot: 3, dash: true },
    ],
    foot: `Belgium total. ${ELIA} ods210 (live) / ods209.`,
  },
  {
    key: 'da', title: 'Day-ahead prices: Belgium and neighbours', unit: '€/MWh', digits: 2, back: 24, ahead: 36, zero: true,
    lines: [
      { id: 'be.price.da', label: 'Belgium', slot: 1, step: true },
      { id: 'nl.price.da', label: 'Netherlands', slot: 2, step: true },
      { id: 'fr.price.da', label: 'France', slot: 3, step: true },
      { id: 'de-lu.price.da', label: 'Germany-Lux.', slot: 4, step: true },
    ],
    foot: `Tomorrow's prices appear after the day-ahead auction (about 13:00). ${EC}.`,
  },
  {
    key: 'flows', title: 'Cross-border physical flows', unit: 'MW', digits: 0, back: 24, ahead: 0, zero: true,
    lines: [
      { id: 'be.flow.france', label: 'France', slot: 1 },
      { id: 'be.flow.netherlands', label: 'Netherlands', slot: 2 },
      { id: 'be.flow.germany', label: 'Germany', slot: 3 },
      { id: 'be.flow.united-kingdom', label: 'United Kingdom', slot: 4 },
      { id: 'be.flow.luxembourg', label: 'Luxembourg', slot: 5 },
    ],
    foot: `Physical flow at each border, sign as published by Elia. ${ELIA} ods160 (live) / ods026.`,
  },
  {
    key: 'bal', title: 'Balancing activations (1 min)', unit: 'MW', digits: 0, back: 6, ahead: 0,
    lines: [
      { id: 'be.balancing.afrr_up_1m', label: 'aFRR up', slot: 1 },
      { id: 'be.balancing.afrr_down_1m', label: 'aFRR down', slot: 2 },
      { id: 'be.balancing.igcc_up_1m', label: 'IGCC up', slot: 3 },
      { id: 'be.balancing.igcc_down_1m', label: 'IGCC down', slot: 4 },
    ],
    foot: `Last 6 hours. ${ELIA} ods169; history builds up while the collector runs.`,
  },
]

const ALL_IDS = [...new Set(CHARTS.flatMap((c) => c.lines.map((l) => l.id)))]
const TILE_IDS = [
  'be.imbalance.price', 'be.imbalance.si_1m', 'be.load.measured', 'be.load.forecast_da', 'be.wind.measured',
  'be.wind.forecast_da', 'be.wind.capacity', 'be.solar.measured', 'be.solar.forecast_da', 'be.solar.capacity',
  'be.price.da', 'nl.price.da', 'fr.price.da', 'de-lu.price.da',
]

function Tile({ label, l, unit, digits, maxAgeMin, now, sub, quality = false }: {
  label: string; l?: Latest; unit: string; digits: number; maxAgeMin?: number; now: number; sub?: React.ReactNode; quality?: boolean
}) {
  return (
    <div className="tile">
      <div className="tile-label">{label}</div>
      <div className="tile-value">
        {l ? fmtNum(l.value, digits) : '–'}
        <span className="unit">{unit}</span>
      </div>
      <div className="tile-meta">
        {maxAgeMin !== undefined && <FreshBadge ts={l?.ts} maxAgeMin={maxAgeMin} now={now} />}
        {l && <span>{fmtWhen(l.ts)}</span>}
        {quality && l && <QualityBadge quality={l.quality} />}
      </div>
      {sub && <div className="tile-sub">{sub}</div>}
    </div>
  )
}

export default function Live() {
  const now = useNow(15000)
  const theme = useThemeVersion()
  const latest = usePoll((s) => api.latest(TILE_IDS, s), [], 30000)
  const obs = usePoll<ObservationsResp>(
    (s) => {
      const n = Date.now()
      return api.observations(ALL_IDS, new Date(n - 25 * 3600e3), new Date(n + 37 * 3600e3), 4000, s)
    },
    [],
    60000,
  )
  const events = usePoll((s) => api.events({ limit: 6 }, s), [], 60000)
  const news = usePoll((s) => api.news({ limit: 8, scope: 'energy,regulator,tso' }, s), [], 120000)

  const L = latest.data ?? {}
  const pct = (a?: Latest, b?: Latest) => (a && b && b.value > 0 ? `${fmtNum((a.value / b.value) * 100, 0)}% of monitored capacity` : null)
  const vsDa = (a?: Latest, b?: Latest) =>
    a && b ? `Day-ahead forecast ${fmtNum(b.value, 0)} MW (${a.value - b.value >= 0 ? '+' : '−'}${fmtNum(Math.abs(a.value - b.value), 0)})` : null

  const charts = useMemo(() => {
    const nowS = now / 1000
    return CHARTS.map((c) => ({
      spec: c,
      xMin: nowS - c.back * 3600,
      xMax: nowS + Math.max(c.ahead, 0.25) * 3600,
      lines: c.lines.map<ChartLine>((l) => ({
        id: l.id, label: l.label, color: slotColor(l.slot), dash: l.dash, step: l.step, data: obs.data?.series[l.id],
      })),
    }))
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [obs.data, theme, Math.floor(now / 60000)])

  const si = L['be.imbalance.si_1m']
  return (
    <>
      <div className="page-head">
        <div>
          <h1>Live: Belgian power system</h1>
          <p>Near real-time data from Elia Open Data and day-ahead auction results. Tiles refresh every 30 s, charts every minute. Times are Brussels time.</p>
        </div>
        <div className="row small muted">
          {obs.updatedAt && <span>Charts updated {fmtWhen(new Date(obs.updatedAt))}</span>}
          <button className="btn" onClick={() => { latest.refresh(); obs.refresh(); events.refresh(); news.refresh() }}>Refresh</button>
        </div>
      </div>
      <ErrorNote error={latest.error || obs.error} />

      <div className="grid tiles">
        <Tile label="Imbalance price (quarter-hour)" l={L['be.imbalance.price']} unit="€/MWh" digits={2} maxAgeMin={45} now={now} quality
          sub={L['be.price.da'] ? `Day-ahead now ${fmtNum(L['be.price.da'].value, 2)} €/MWh` : null} />
        <Tile label="System imbalance (1 min)" l={si} unit="MW" digits={0} maxAgeMin={10} now={now}
          sub={si ? (si.value < 0 ? 'System short: upward regulation' : 'System long: downward regulation') : null} />
        <Tile label="Total load" l={L['be.load.measured']} unit="MW" digits={0} maxAgeMin={75} now={now}
          sub={vsDa(L['be.load.measured'], L['be.load.forecast_da'])} />
        <Tile label="Wind" l={L['be.wind.measured']} unit="MW" digits={0} maxAgeMin={75} now={now}
          sub={pct(L['be.wind.measured'], L['be.wind.capacity']) ?? vsDa(L['be.wind.measured'], L['be.wind.forecast_da'])} />
        <Tile label="Solar" l={L['be.solar.measured']} unit="MW" digits={0} maxAgeMin={75} now={now}
          sub={pct(L['be.solar.measured'], L['be.solar.capacity'])} />
        <Tile label="Day-ahead price now (BE)" l={L['be.price.da']} unit="€/MWh" digits={2} now={now}
          sub={['nl', 'fr', 'de-lu'].map((z) => L[`${z}.price.da`] ? `${z.toUpperCase()} ${fmtNum(L[`${z}.price.da`].value, 0)}` : null).filter(Boolean).join(' · ') || null} />
      </div>

      <div className="grid two">
        {charts.map(({ spec, xMin, xMax, lines }) => (
          <Card key={spec.key} title={spec.title} unit={spec.unit} foot={spec.foot}
            right={<Link className="small" to={`/explore?ids=${spec.lines.map((l) => l.id).join(',')}&range=7d`}>Explore →</Link>}>
            <TimeChart lines={lines} unit={spec.unit} digits={spec.digits} xMin={xMin} xMax={xMax} nowLine zeroLine={spec.zero} height={230}
              emptyText={obs.loading ? 'Loading…' : 'No data yet: the collector may still be starting'} />
          </Card>
        ))}
      </div>

      <div className="grid two" style={{ marginTop: 16 }}>
        <Card title="Latest anomaly events" right={<Link className="small" to="/events">All events →</Link>}
          foot="Rule-based detection (thresholds, forecast misses). No AI involved yet.">
          <ErrorNote error={events.error} />
          {events.data && events.data.events.length === 0 && <div className="muted small">No events yet.</div>}
          <ul className="list">{events.data?.events.map((e) => <EventRow key={e.id} e={e} />)}</ul>
        </Card>
        <Card title="Latest energy news" right={<Link className="small" to="/news">All news →</Link>}
          foot="From open RSS feeds and Elia's open-data news. Not yet filtered for relevance.">
          <ErrorNote error={news.error} />
          <ul className="list">{news.data?.items.map((n) => <NewsRow key={n.id} n={n} showSummary={false} />)}</ul>
        </Card>
      </div>
    </>
  )
}
