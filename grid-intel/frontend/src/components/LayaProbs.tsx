/* Laya's answer as probabilities (serve_laya.py): send it or not, the level, and each specialist against the cut-off
   (LAYA_AGENT_P). Used on Admin -> Laya and Admin -> Pipeline. */
import type { LayaRaw } from '../api'

const pct = (v: number | null | undefined) => (v === null || v === undefined ? '–' : `${Math.round(v * 100)}%`)

/** The answer serve_laya.py gave, if this decision came from it (a generative model's answer has no probabilities). */
export function parseRaw(raw: string | null | undefined): LayaRaw | null {
  if (!raw) return null
  try {
    const r = JSON.parse(raw)
    return typeof r?.p_important === 'number' && Array.isArray(r.agents) ? r as LayaRaw : null
  } catch { return null }
}

/** Laya's probabilities for one card: send it or not, the level, and each specialist against the cut-off. */
export function LayaProbs({ r, agentP, names }: { r: LayaRaw; agentP: number; names: Record<string, string> }) {
  const ranked = [...r.agents].sort((a, b) => b.p - a.p)
  const over = ranked.filter((a) => a.p >= agentP).slice(0, 3)
  const sent = new Set((r.important ? (over.length ? over : ranked.slice(0, 1)) : []).map((a) => a.id))
  return (
    <div className="laya-probs">
      <div className="small">
        Send it: <b>{pct(r.p_important)}</b> sure ({r.important ? 'yes' : 'no'}) · level <b>{r.level_name}</b>
        {r.seconds ? <span className="muted"> · {r.seconds.toFixed(1)} s</span> : null}
      </div>
      <div className="small muted">Specialists{r.important ? `: sent when at least ${pct(agentP)} sure (the line), at most 3` : ': none sent, as the story is not sent'}</div>
      <div className="prob-list">
        {ranked.map((a) => (
          <div className="prob-row" key={a.id} title={`${names[a.id] ?? a.id}: ${pct(a.p)}${sent.has(a.id) ? ', sent' : ''}`}>
            <span className="prob-name">{names[a.id] ?? a.id}</span>
            <span className="prob-track">
              <span className={`prob-fill ${sent.has(a.id) ? 'on' : ''}`} style={{ width: `${Math.max(a.p * 100, 1)}%` }} />
              <span className="prob-cut" style={{ left: `${agentP * 100}%` }} />
            </span>
            <span className="prob-val">{pct(a.p)}</span>
          </div>
        ))}
      </div>
    </div>
  )
}
