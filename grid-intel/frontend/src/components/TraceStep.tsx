/* One numbered step of a trace on Admin -> Pipeline (change stories and news). */
import type { ReactNode } from 'react'

export function Step({ n, icon, title, sub, children }: { n: number; icon: ReactNode; title: string; sub?: ReactNode; children: ReactNode }) {
  return (
    <section className="trace-step">
      <div className="trace-rail"><span className="trace-n">{n}</span></div>
      <div className="trace-body">
        <h3>{icon}{title}{sub ? <span className="small muted trace-sub">{sub}</span> : null}</h3>
        {children}
      </div>
    </section>
  )
}
