import { useCallback, useEffect, useRef, useState } from 'react'

export type Async<T> = { data: T | undefined; error: string | null; loading: boolean; refresh: () => void; updatedAt: number | null }

/**
 * Run `fn` when deps change and, if `intervalMs` is set, keep polling. Stale responses are dropped.
 */
export function usePoll<T>(fn: (signal: AbortSignal) => Promise<T>, deps: unknown[], intervalMs?: number): Async<T> {
  const [data, setData] = useState<T>()
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [updatedAt, setUpdatedAt] = useState<number | null>(null)
  const [tick, setTick] = useState(0)
  const fnRef = useRef(fn)
  fnRef.current = fn

  useEffect(() => {
    const ctrl = new AbortController()
    setLoading(true)
    fnRef
      .current(ctrl.signal)
      .then((d) => {
        if (ctrl.signal.aborted) return
        setData(d)
        setError(null)
        setUpdatedAt(Date.now())
      })
      .catch((e: unknown) => {
        if (ctrl.signal.aborted) return
        setError(e instanceof Error ? e.message : String(e))
      })
      .finally(() => {
        if (!ctrl.signal.aborted) setLoading(false)
      })
    return () => ctrl.abort()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, tick])

  useEffect(() => {
    if (!intervalMs) return
    const id = window.setInterval(() => {
      if (document.visibilityState === 'visible') setTick((t) => t + 1)
    }, intervalMs)
    return () => window.clearInterval(id)
  }, [intervalMs])

  const refresh = useCallback(() => setTick((t) => t + 1), [])
  return { data, error, loading, refresh, updatedAt }
}

/** Re-render every `ms` (for "x min ago" labels). */
export function useNow(ms = 30000): number {
  const [now, setNow] = useState(Date.now())
  useEffect(() => {
    const id = window.setInterval(() => setNow(Date.now()), ms)
    return () => window.clearInterval(id)
  }, [ms])
  return now
}
