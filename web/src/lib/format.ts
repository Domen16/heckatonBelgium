/** Dates are shown in UTC, like the data and the API (Elia quarter-hours are UTC). */
const TZ = "UTC";

export function fmtDate(iso: string | null | undefined): string {
  if (!iso) return "";
  return new Date(iso).toLocaleDateString("en-GB", { day: "2-digit", month: "short", year: "numeric", timeZone: TZ });
}

export function fmtShortDate(iso: string | null | undefined): string {
  if (!iso) return "";
  return new Date(iso).toLocaleDateString("en-GB", { day: "2-digit", month: "short", timeZone: TZ });
}

export function fmtDateTime(iso: string | null | undefined): string {
  if (!iso) return "";
  const d = new Date(iso);
  return (
    d.toLocaleDateString("en-GB", { day: "2-digit", month: "short", year: "numeric", timeZone: TZ }) +
    " " +
    d.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit", timeZone: TZ }) +
    " UTC"
  );
}

export function fmtTime(iso: string | null | undefined): string {
  if (!iso) return "";
  return new Date(iso).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit", timeZone: TZ });
}

/** "14:15–19:00 UTC, 03 Dec 2026" or "03 Dec 2026" */
export function fmtRange(from: string, to: string | null): string {
  if (!to || to === from) {
    const t = fmtTime(from);
    return t === "00:00" ? fmtDate(from) : fmtDateTime(from);
  }
  const sameDay = fmtDate(from) === fmtDate(to);
  return sameDay
    ? `${fmtDate(from)}, ${fmtTime(from)}–${fmtTime(to)} UTC`
    : `${fmtDateTime(from)} → ${fmtDateTime(to)}`;
}

export function timeAgo(iso: string, now = Date.now()): string {
  const s = Math.round((now - new Date(iso).getTime()) / 1000);
  if (s < 60) return "just now";
  const m = Math.round(s / 60);
  if (m < 60) return `${m} min ago`;
  const h = Math.round(m / 60);
  if (h < 24) return `${h} h ago`;
  const d = Math.round(h / 24);
  if (d < 30) return `${d} d ago`;
  return fmtDate(iso);
}

export function fmtUsd(n: number | null | undefined): string {
  if (n == null) return "";
  if (n === 0) return "$0";
  if (n < 0.01) return `$${n.toFixed(4)}`;
  return `$${n.toFixed(2)}`;
}
