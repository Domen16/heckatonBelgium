import { lazy, Suspense, type ReactNode } from 'react'
import ReactMarkdown, { type Components } from 'react-markdown'
import rehypeKatex from 'rehype-katex'
import remarkGfm from 'remark-gfm'
import remarkMath from 'remark-math'
import 'katex/dist/katex.min.css'
import type { ChartSpec } from '../../api'
import { ChartFigure } from './Charts'
import { Cite } from './Cite'

const Mermaid = lazy(() => import('./Mermaid'))

/**
 * Outside code blocks: citation markers [n] become links the renderer turns into pills, and a chart placeholder
 * [[chart:n]] on its own line becomes a ```chart block. Unplaced charts are appended at the end.
 */
export function prepare(md: string, charts: ChartSpec[]): string {
  const parts = md.split(/(```[\s\S]*?(?:```|$))/g)
  const placed = new Set<number>()
  const out = parts.map((p) => {
    // Mermaid drops a bare < or > inside a label: use its entity codes.
    if (p.startsWith('```mermaid')) return p.replace(/"([^"\n]*)"/g, (_m, t: string) => `"${t.replace(/</g, '#60;').replace(/>/g, '#62;')}"`)
    if (p.startsWith('```')) return p
    return p
      // A formula alone on its line, $$...$$, is display maths (the parser would read it as inline).
      .replace(/^[ \t]*\$\$([^\n]+?)\$\$[ \t]*$/gm, (_m, f: string) => `$$\n${f.trim()}\n$$`)
      .replace(/[ \t]+([.,;:!?])(?=\s|$)/g, '$1')
      .replace(/\[\[chart:(\d+)\]\]/g, (_m, n) => { placed.add(Number(n)); return `\n\n\`\`\`chart\n${n}\n\`\`\`\n\n` })
      // "[1, 3]" or "[1, Change]" from a model: one marker per source number.
      .replace(/\[(\d{1,3}(?:\s*[,;]\s*(?:\d{1,3}|[A-Za-z][A-Za-z ]*))+)\](?!\()/g, (_m, s: string) =>
        s.split(/[,;]/).map((x) => x.trim()).filter((x) => /^\d+$/.test(x)).map((x) => `[${x}]`).join(''))
      .replace(/\[(\d{1,3})\](?!\()/g, '[$1](#cite-$1)')
      // Units written as maths ($MW$, $€/MWh$) read better as plain text.
      .replace(/\$\s*((?:k|M|G|T)?Wh?|€(?:\/[MGk]?Wh)?|EUR\/[MGk]?Wh|%|MW\/min)\s*\$/g, (_m, u) => u)
  }).join('')
  const rest = charts.filter((c) => !placed.has(c.n)).map((c) => `\n\n\`\`\`chart\n${c.n}\n\`\`\``).join('')
  return out + rest
}

export default function Markdown({ text, charts = [] }: { text: string; charts?: ChartSpec[] }) {
  const byN = new Map(charts.map((c) => [c.n, c]))
  const components: Components = {
    a: ({ href, children }) => {
      const m = href?.match(/^#cite-(\d+)$/)
      if (m) return <Cite n={Number(m[1])} />
      const ext = href && /^https?:/.test(href)
      return <a href={href} target={ext ? '_blank' : undefined} rel={ext ? 'noreferrer noopener' : undefined}>{children}</a>
    },
    pre: ({ children }) => <>{children}</>,
    code: ({ className, children }) => {
      const lang = /language-(\w+)/.exec(className ?? '')?.[1]
      const src = String(children ?? '').replace(/\n$/, '')
      if (lang === 'chart') {
        const c = byN.get(Number(src.trim()))
        return c ? <ChartFigure c={c} /> : null
      }
      if (lang === 'mermaid') return <Suspense fallback={<div className="figure"><div className="skeleton" style={{ height: 160 }} /></div>}><Mermaid code={src} /></Suspense>
      if (lang || src.includes('\n')) return <pre><code className={className}>{src}</code></pre>
      return <code>{children}</code>
    },
    table: ({ children }) => <div className="table-scroll"><table>{children}</table></div>,
  }
  return (
    <div className="md">
      <ReactMarkdown remarkPlugins={[remarkGfm, [remarkMath, { singleDollarTextMath: true }]]} rehypePlugins={[[rehypeKatex, { throwOnError: false, strict: 'ignore' }]]}
        components={components}>
        {prepare(text, charts)}
      </ReactMarkdown>
    </div>
  )
}

export type { ReactNode }
