import { Link } from 'react-router-dom'
import { api } from '../api'
import { Badge, Card, ErrorNote } from '../components/ui'
import { fmtAgo, fmtBytes, fmtDate, fmtDayTime, fmtNum, fmtSpan } from '../format'
import { useNow, usePoll } from '../hooks'

export default function Sources() {
  const now = useNow(15000)
  const st = usePoll((s) => api.status(s), [], 15000)
  const cat = usePoll((s) => api.series(s), [], 60000)
  const feeds = usePoll((s) => api.newsSources(s), [], 60000)
  const ai = usePoll((s) => api.aiStatus(s), [], 60000)
  const d = st.data

  const backfills = (d?.sync_state ?? []).filter((s) => s.key.startsWith('backfill:'))
  const progress = (oldest: string | null, target: string | null, done: boolean) => {
    if (done) return 1
    if (!oldest || !target) return 0
    const total = now - new Date(target).getTime()
    return total > 0 ? Math.min(1, Math.max(0, (now - new Date(oldest).getTime()) / total)) : 1
  }

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Sources and collector status</h1>
          <p>What is collected, from where, under which licence, and whether each job is healthy. Every outbound request identifies itself honestly; sites that block automated clients are not collected.</p>
        </div>
      </div>
      <ErrorNote error={st.error} />

      {d && (
        <div className="grid tiles">
          <div className="tile"><div className="tile-label">Observations (estimate)</div><div className="tile-value">{fmtNum(d.db.observations_estimate)}</div></div>
          <div className="tile"><div className="tile-label">Series</div><div className="tile-value">{fmtNum(d.db.series)}</div></div>
          <div className="tile"><div className="tile-label">News items</div><div className="tile-value">{fmtNum(d.db.news)}</div></div>
          <div className="tile"><div className="tile-label">Events</div><div className="tile-value">{fmtNum(d.db.events)}</div></div>
          <div className="tile"><div className="tile-label">Database size</div><div className="tile-value">{fmtBytes(d.db.db_bytes)}</div></div>
          <div className="tile">
            <div className="tile-label">ENTSO-E collector</div>
            <div className="tile-value" style={{ fontSize: 16, marginTop: 8 }}>
              {d.config.entsoe_enabled ? <Badge kind="good">Enabled</Badge> : <Badge kind="neutral">Off (no token)</Badge>}
            </div>
          </div>
        </div>
      )}

      <div className="stack">
        <Card title="Collector jobs" foot={d ? `Backfill from ${fmtDate(d.config.backfill_start)} · price zones ${d.config.price_zones.join(', ')} · User-Agent “${d.config.user_agent}”` : undefined}>
          <div className="table-wrap">
            <table className="data">
              <thead><tr><th>Job</th><th>Status</th><th>Last run</th><th>Last success</th><th className="num">Rows changed</th><th className="num">Runs / errors (24 h)</th><th>Message</th></tr></thead>
              <tbody>
                {d?.jobs.map((j) => (
                  <tr key={j.job}>
                    <td className="mono">{j.job}</td>
                    <td>
                      {j.status === 'ok' && <Badge kind="good">OK</Badge>}
                      {j.status === 'running' && <Badge kind="neutral">Running</Badge>}
                      {j.status === 'error' && <Badge kind="critical">Error</Badge>}
                    </td>
                    <td className="nowrap">{fmtAgo(j.started_at, now)}{j.finished_at ? ` · ${fmtSpan((new Date(j.finished_at).getTime() - new Date(j.started_at).getTime()) / 1000)}` : ''}</td>
                    <td className="nowrap">{fmtAgo(j.last_ok, now)}</td>
                    <td className="num">{fmtNum(j.n_rows)}</td>
                    <td className="num">{j.runs_24h} / {j.errors_24h}</td>
                    <td className="small muted" style={{ maxWidth: 420, wordBreak: 'break-word' }}>{j.message}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>

        <Card title="AI layer" foot="Facts, alerts and news ranking work without any model. The LLM only writes briefings and answers chat; the local classifier only labels news.">
          {ai.data && (
            <dl className="kv">
              <dt>Writer and chat LLM</dt>
              <dd>{ai.data.llm.provider ? <Badge kind="good">{ai.data.llm.provider}: {ai.data.llm.model}</Badge> : <Badge kind="neutral">Off (no GEMINI_API_KEY or ANTHROPIC_API_KEY)</Badge>}</dd>
              <dt>Local classifier</dt>
              <dd>{!ai.data.classifier.enabled ? <Badge kind="neutral">Off (CLASSIFIER_URL empty)</Badge>
                : ai.data.classifier.reachable ? <Badge kind="good">{ai.data.classifier.model} at {ai.data.classifier.url}</Badge>
                  : <Badge kind="critical">{ai.data.classifier.model}: not reachable at {ai.data.classifier.url}</Badge>}</dd>
              <dt>Labels</dt><dd>{Object.entries(ai.data.labels).map(([k, v]) => `${k} ${fmtNum(v)}`).join(' · ') || 'none yet'} (<Link to="/admin/labels">review</Link>)</dd>
              <dt>Briefings</dt><dd>{fmtNum(ai.data.briefings.total)} stored, {fmtNum(ai.data.briefings.with_text)} with written text</dd>
              <dt>Chat questions</dt><dd>{fmtNum(ai.data.chats)}</dd>
            </dl>
          )}
        </Card>

        <Card title="Historical backfill" foot="Walks backwards from today in 31-day chunks, newest first. Resumes after a restart.">
          <div className="table-wrap">
            <table className="data">
              <thead><tr><th>Source</th><th>Progress</th><th>Covered back to</th><th>Target</th><th>Last chunk</th></tr></thead>
              <tbody>
                {backfills.map((b) => {
                  const p = progress(b.oldest, b.target, b.done)
                  return (
                    <tr key={b.key}>
                      <td className="mono">{b.key.replace('backfill:', '')}</td>
                      <td>
                        <div className="row">
                          <div className="progress" style={{ width: 160 }}><div style={{ width: `${p * 100}%` }} /></div>
                          {b.done ? <Badge kind="good">Done</Badge> : <span className="small muted">{Math.round(p * 100)}%</span>}
                        </div>
                      </td>
                      <td className="nowrap">{fmtDate(b.oldest)}</td>
                      <td className="nowrap">{fmtDate(b.target)}</td>
                      <td className="small muted">{b.info}</td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        </Card>

        <Card title="Series catalogue" foot="Click a series to open it in the Explorer.">
          <ErrorNote error={cat.error} />
          <div className="table-wrap">
            <table className="data">
              <thead><tr><th>Category</th><th>Series</th><th>Unit</th><th>Resolution</th><th className="num">Points</th><th>First</th><th>Last</th><th>Source · licence</th></tr></thead>
              <tbody>
                {cat.data?.series.map((s) => (
                  <tr key={s.id}>
                    <td className="small muted nowrap">{s.category}</td>
                    <td><Link to={`/explore?ids=${s.id}&range=30d`}>{s.name}</Link><div className="mono muted">{s.id}</div></td>
                    <td className="nowrap">{s.unit}</td>
                    <td className="small nowrap">{s.resolution}</td>
                    <td className="num">{fmtNum(s.n)}</td>
                    <td className="small nowrap">{fmtDate(s.first_ts)}</td>
                    <td className="small nowrap">{fmtDayTime(s.last_ts)}</td>
                    <td className="small">{s.source_url ? <a href={s.source_url} target="_blank" rel="noreferrer">{s.source}</a> : s.source}<div className="muted">{s.license}</div></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>

        <Card title="News feeds">
          <div className="table-wrap">
            <table className="data">
              <thead><tr><th>Source</th><th>Scope</th><th>Language</th><th className="num">Items</th><th>Latest item</th><th>Feed</th></tr></thead>
              <tbody>
                {feeds.data?.configured.map((f) => {
                  const s = feeds.data!.sources.find((x) => x.source === f.source)
                  return (
                    <tr key={f.source}>
                      <td>{f.source}</td>
                      <td className="small">{f.scope}</td>
                      <td className="small">{f.language.toUpperCase()}</td>
                      <td className="num">{fmtNum(s?.n ?? 0)}</td>
                      <td className="small nowrap">{fmtAgo(s?.last_published, now)}</td>
                      <td className="small"><a href={f.url} target="_blank" rel="noreferrer">{new URL(f.url).hostname}</a></td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        </Card>

        {d && d.recent_errors.length > 0 && (
          <Card title="Recent errors">
            <ul className="list small">
              {d.recent_errors.map((e, i) => (
                <li key={i}><span className="mono">{e.job}</span> · {fmtAgo(e.started_at, now)}<div className="muted" style={{ wordBreak: 'break-word' }}>{e.message}</div></li>
              ))}
            </ul>
          </Card>
        )}

        <Card title="Direct database access">
          <p className="small">Postgres is published on this machine only (127.0.0.1). Connect with psql, DBeaver or pandas using the credentials in your <code>.env</code>:</p>
          <pre className="notice mono" style={{ overflowX: 'auto' }}>psql "postgresql://$POSTGRES_USER:$POSTGRES_PASSWORD@localhost:$DB_PORT/$POSTGRES_DB"</pre>
          <p className="small muted">Tables: series, observations (series_id, ts, value, quality), news_items, events, collector_runs, sync_state.</p>
        </Card>
      </div>
    </>
  )
}
