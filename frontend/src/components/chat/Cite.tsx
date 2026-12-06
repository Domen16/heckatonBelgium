import { createContext, useContext, useState } from 'react'
import { createPortal } from 'react-dom'
import type { ChatSource } from '../../api'

/** The sources of the answer being rendered, by number. */
export const CiteContext = createContext<{ sources: Map<number, ChatSource>; flash: (n: number) => void }>({
  sources: new Map(), flash: () => undefined,
})

const KIND: Record<ChatSource['kind'], string> = { data: 'Data', news: 'News', event: 'Anomaly event' }

/** A citation marker: a small numbered pill; hover shows the source, click jumps to it. */
export function Cite({ n }: { n: number }) {
  const { sources, flash } = useContext(CiteContext)
  const [pos, setPos] = useState<{ x: number; y: number } | null>(null)
  const s = sources.get(n)
  return (
    <>
      <a className="cite" href={`#src-${n}`} role="doc-noteref" aria-label={s ? `Source ${n}: ${s.title}` : `Source ${n}`}
        onClick={(e) => { e.preventDefault(); flash(n) }}
        onMouseEnter={(e) => { const r = e.currentTarget.getBoundingClientRect(); setPos({ x: r.left, y: r.bottom }) }}
        onMouseLeave={() => setPos(null)}>{n}</a>
      {pos && s && createPortal(
        <div className="cite-pop" style={{ left: Math.min(pos.x, window.innerWidth - 360), top: pos.y + 6 }}>
          <b>{s.title}</b>
          <span>{[KIND[s.kind], s.publisher, s.date].filter(Boolean).join(' · ')}</span>
        </div>, document.body)}
    </>
  )
}

/** "[1][3]" as pills. */
export function CiteMarks({ text }: { text: string }) {
  const ns = [...text.matchAll(/\[(\d+)\]/g)].map((m) => Number(m[1]))
  return <>{ns.map((n) => <Cite key={n} n={n} />)}</>
}
