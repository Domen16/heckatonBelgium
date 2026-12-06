import { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { ArrowRight } from 'lucide-react'
import { api } from '../api'
import { Logo } from '../components/brand'
import { skipOnboarding, useProfile } from '../profile'

export const ONBOARDING_KEY = 'onboarding-draft'

const EXAMPLES = [
  { label: 'Balancing analyst', text: 'I work on balancing: aFRR and mFRR activations, the imbalance price and how batteries bid. I prepare the monthly imbalance report.' },
  { label: 'Key account manager', text: 'Key account manager for BSPs and aggregators. I need to know about their projects, consultation answers and anything on flexibility or storage.' },
  { label: 'Market design', text: 'Market design: CRM auctions, market coupling and 15-minute products. I follow ACER and CREG decisions and EU network codes.' },
  { label: 'Wind integration', text: 'I follow offshore and onshore wind: forecast errors, curtailment, negative prices and what they do to the imbalance.' },
]

const PHASES = [
  'Reading your description…',
  'Matching it against 80+ graphs, news topics, markets and companies…',
  'Setting alert levels from 90 days of data…',
  'Checking which graphs move together…',
]

export default function Welcome() {
  const nav = useNavigate()
  const { profile } = useProfile()
  const [label, setLabel] = useState('')
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const [phase, setPhase] = useState(0)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (!busy) return
    const t = window.setInterval(() => setPhase((p) => Math.min(p + 1, PHASES.length - 1)), 3500)
    return () => window.clearInterval(t)
  }, [busy])

  const go = async () => {
    setBusy(true); setPhase(0); setError(null)
    try {
      const suggestion = await api.suggestProfile(text)
      sessionStorage.setItem(ONBOARDING_KEY, JSON.stringify({ label: label.trim(), description: text, suggestion }))
      nav('/me?onboarding=1')
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
      setBusy(false)
    }
  }
  const ready = text.trim().length >= 15 && !busy

  return (
    <div className="welcome">
      <div className="welcome-card">
        <div className="mark"><Logo /></div>
        <h1>What do you work on?</h1>
        <p className="lede">
          Describe your role in a few sentences. Grid Intel picks the graphs, news and alerts that matter for your work, and
          you stay in control of every choice.
        </p>
        <div className="panel">
          <input className="role" value={label} maxLength={80} placeholder="Role title, e.g. Balancing analyst" onChange={(e) => setLabel(e.target.value)} disabled={busy} />
          <textarea autoFocus value={text} maxLength={4000} disabled={busy}
            placeholder="I work on… Which products, markets, companies, reports or decisions? Describe the work, not the person."
            onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => { if (e.key === 'Enter' && (e.metaKey || e.ctrlKey) && ready) go() }} />
          <div className="actions">
            {busy ? (
              <div className="thinking-line"><span className="spinner" /><span className="shimmer-text">{PHASES[phase]}</span></div>
            ) : (
              <span className="small faint">{text.trim().length < 15 ? 'A sentence or two is enough.' : '⌘ Enter to continue'}</span>
            )}
            <button className="btn primary large" disabled={!ready} onClick={go}>Continue <ArrowRight /></button>
          </div>
          {error && <div className="notice error-text" style={{ marginTop: 12 }}>Could not make suggestions: {error}</div>}
        </div>
        {!busy && (
          <div className="examples">
            <span className="small faint">Try an example:</span>
            {EXAMPLES.map((x) => (
              <button key={x.label} className="chip" onClick={() => { setText(x.text); setLabel(x.label) }}>{x.label}</button>
            ))}
          </div>
        )}
        <div className="steps">
          <div><b><span>1</span>Describe your work</b>In your own words. No names or contact details.</div>
          <div><b><span>2</span>Review the suggestions</b>Every graph, topic and alert level comes with a reason. Keep what fits.</div>
          <div><b><span>3</span>Get your dashboard</b>Your graphs, your alerts, news ranked for you, and an assistant that knows your setup.</div>
        </div>
        <p className="fine">
          Your text is sent to the language model provider to make the suggestions. Alert levels are computed from the data, never
          made up by the model. {profile
            ? <Link to="/">Back to my dashboard</Link>
            : <button className="btn ghost tiny" onClick={() => { skipOnboarding(); nav('/') }}>Explore without a profile</button>}
        </p>
      </div>
    </div>
  )
}
