export const TZ = 'Europe/Brussels'

type DateLike = string | number | Date

const toDate = (d: DateLike) => (d instanceof Date ? d : typeof d === 'number' ? new Date(d * 1000) : new Date(d))

const fTime = new Intl.DateTimeFormat('en-GB', { timeZone: TZ, hour: '2-digit', minute: '2-digit' })
const fDayTime = new Intl.DateTimeFormat('en-GB', { timeZone: TZ, day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })
const fFull = new Intl.DateTimeFormat('en-GB', { timeZone: TZ, weekday: 'short', day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' })
const fDate = new Intl.DateTimeFormat('en-GB', { timeZone: TZ, day: 'numeric', month: 'short', year: 'numeric' })

/** 17:45 (today) or 4 Dec 17:45 */
export function fmtWhen(d: DateLike | null | undefined): string {
  if (d === null || d === undefined) return '–'
  const date = toDate(d)
  const sameDay = fDate.format(date) === fDate.format(new Date())
  return sameDay ? fTime.format(date) : fDayTime.format(date)
}
export const fmtFull = (d: DateLike | null | undefined) => (d == null ? '–' : fFull.format(toDate(d)))
export const fmtDate = (d: DateLike | null | undefined) => (d == null ? '–' : fDate.format(toDate(d)))
export const fmtDayTime = (d: DateLike | null | undefined) => (d == null ? '–' : fDayTime.format(toDate(d)))
const fDayTimeY = new Intl.DateTimeFormat('en-GB', { timeZone: TZ, day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' })
const fYear = new Intl.DateTimeFormat('en-GB', { timeZone: TZ, year: 'numeric' })
/** 4 Dec, 17:45 this year; 1 Dec 2025, 00:00 in another year (outages and plans can span years). */
export function fmtDayTimeY(d: DateLike | null | undefined): string {
  if (d == null) return '–'
  const date = toDate(d)
  return fYear.format(date) === fYear.format(new Date()) ? fDayTime.format(date) : fDayTimeY.format(date)
}

export function fmtAgo(d: DateLike | null | undefined, now = Date.now()): string {
  if (d == null) return 'never'
  const s = Math.round((now - toDate(d).getTime()) / 1000)
  if (s < -60) return `in ${fmtSpan(-s)}`
  if (s < 45) return 'just now'
  return `${fmtSpan(s)} ago`
}

export function fmtSpan(seconds: number): string {
  const s = Math.abs(seconds)
  if (s < 90) return `${Math.round(s)} s`
  if (s < 90 * 60) return `${Math.round(s / 60)} min`
  if (s < 10 * 3600) {
    const h = Math.floor(s / 3600)
    const m = Math.round((s % 3600) / 60)
    return m === 0 ? `${h} h` : m === 60 ? `${h + 1} h` : `${h} h ${m} min`
  }
  if (s < 36 * 3600) return `${Math.round(s / 3600)} h`
  return `${Math.round(s / 86400)} d`
}

export function digitsFor(unit: string | null | undefined): number {
  return unit && unit.includes('€') ? 2 : unit === '× median' ? 1 : 0
}

const nfCache = new Map<number, Intl.NumberFormat>()
export function fmtNum(v: number | null | undefined, digits = 0): string {
  if (v === null || v === undefined || Number.isNaN(v)) return '–'
  let nf = nfCache.get(digits)
  if (!nf) {
    nf = new Intl.NumberFormat('en-GB', { minimumFractionDigits: digits, maximumFractionDigits: digits })
    nfCache.set(digits, nf)
  }
  return nf.format(v).replace('-', '−')
}

export function fmtCompact(v: number): string {
  const a = Math.abs(v)
  if (a >= 10000) return fmtNum(v / 1000, a >= 100000 ? 0 : 1) + 'k'
  return fmtNum(v, a < 10 && a !== 0 && !Number.isInteger(v) ? 1 : 0)
}

export function fmtBytes(b: number): string {
  if (b > 1e9) return `${(b / 1e9).toFixed(2)} GB`
  if (b > 1e6) return `${(b / 1e6).toFixed(0)} MB`
  return `${(b / 1e3).toFixed(0)} kB`
}

export function fmtBucket(seconds: number): string {
  if (seconds < 3600) return `${seconds / 60}-minute`
  if (seconds < 86400) return `${seconds / 3600}-hour`
  if (seconds === 604800) return 'weekly'
  return `${seconds / 86400}-day`
}

const fAxHM = new Intl.DateTimeFormat('en-GB', { timeZone: TZ, hour: '2-digit', minute: '2-digit' })
const fAxDM = new Intl.DateTimeFormat('en-GB', { timeZone: TZ, day: 'numeric', month: 'short' })
const fAxMY = new Intl.DateTimeFormat('en-GB', { timeZone: TZ, month: 'short', year: 'numeric' })

/** Time-axis tick labels in Brussels time: 24-hour clock, date shown when the day changes. */
export function axisTimeLabels(splits: number[], incr: number): string[] {
  return splits.map((ts, i) => {
    const d = new Date(ts * 1000)
    if (incr >= 28 * 86400) return fAxMY.format(d)
    if (incr >= 86400) return fAxDM.format(d)
    const day = fAxDM.format(d)
    const prevDay = i > 0 ? fAxDM.format(new Date(splits[i - 1] * 1000)) : null
    return i === 0 || day !== prevDay ? `${fAxHM.format(d)}\n${day}` : fAxHM.format(d)
  })
}
