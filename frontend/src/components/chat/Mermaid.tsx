import { useEffect, useId, useState } from 'react'
import { cssVar, useThemeVersion } from '../../theme'

type MermaidApi = typeof import('mermaid')['default']
let loading: Promise<MermaidApi> | null = null
const load = () => (loading ??= import('mermaid').then((m) => m.default))

/** A flowchart from a ```mermaid block. Loaded on demand; strict security (no scripts, no HTML labels). */
export default function Mermaid({ code }: { code: string }) {
  const theme = useThemeVersion()
  const uid = useId().replace(/[^a-zA-Z0-9]/g, '')
  const [svg, setSvg] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let alive = true
    load().then(async (mermaid) => {
      mermaid.initialize({
        startOnLoad: false, securityLevel: 'strict', theme: 'base', htmlLabels: false,
        fontFamily: getComputedStyle(document.body).fontFamily,
        flowchart: { curve: 'basis', padding: 14, nodeSpacing: 36, rankSpacing: 44, htmlLabels: false },
        themeVariables: {
          fontSize: '13px', background: cssVar('--surface'), primaryColor: cssVar('--surface-2'), primaryTextColor: cssVar('--ink'),
          primaryBorderColor: cssVar('--axis'), lineColor: cssVar('--ink-3'), secondaryColor: cssVar('--surface'),
          tertiaryColor: cssVar('--surface'), mainBkg: cssVar('--surface-2'), nodeBorder: cssVar('--axis'), clusterBkg: cssVar('--surface'),
          clusterBorder: cssVar('--grid'), edgeLabelBackground: cssVar('--surface'), textColor: cssVar('--ink'), titleColor: cssVar('--ink'),
        },
      })
      try {
        const out = await mermaid.render(`mmd${uid}${theme}`, code)
        if (alive) { setSvg(out.svg); setError(null) }
      } catch (e) {
        if (alive) setError(e instanceof Error ? e.message.split('\n')[0] : String(e))
      }
    })
    return () => { alive = false }
  }, [code, theme, uid])

  if (error) {
    return (
      <div className="figure">
        <div className="fig-sub" style={{ marginBottom: 8 }}>Could not draw this diagram ({error}). The source:</div>
        <pre style={{ margin: 0 }}><code>{code}</code></pre>
      </div>
    )
  }
  return (
    <div className="figure">
      {svg ? <div className="mermaid-box" dangerouslySetInnerHTML={{ __html: svg }} /> : <div className="skeleton" style={{ height: 160 }} />}
    </div>
  )
}
