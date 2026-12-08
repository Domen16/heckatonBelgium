/** Presentation for the Reporting agent's editions and recommendation register. */
import type { RecStatus } from "@/lib/api/models";
import type { Tone } from "@/components/tone-badge";

export const REC_STATUS_LABEL: Record<RecStatus, string> = {
  open: "Open",
  accepted: "Accepted",
  in_progress: "In progress",
  done: "Done",
  dismissed: "Dismissed",
};

export const REC_STATUS_TONE: Record<RecStatus, Tone> = {
  open: "info",
  accepted: "warning",
  in_progress: "warning",
  done: "success",
  dismissed: "neutral",
};

/** Open work first, then by department. Recommendations the latest run no longer holds go last. */
export function sortRecs<T extends { status: RecStatus; supported: boolean; department: string }>(recs: T[]): T[] {
  const rank: Record<RecStatus, number> = { in_progress: 0, accepted: 1, open: 2, done: 3, dismissed: 4 };
  return [...recs].sort(
    (a, b) => Number(b.supported) - Number(a.supported) || rank[a.status] - rank[b.status] || a.department.localeCompare(b.department),
  );
}

/** Group by department, keeping the sorted order inside each group. */
export function byDepartment<T extends { department: string }>(recs: T[]): [string, T[]][] {
  const m = new Map<string, T[]>();
  for (const r of recs) m.set(r.department, [...(m.get(r.department) ?? []), r]);
  return [...m.entries()];
}

/** Matches a strategy suggestion to its register entry: function + text without citations, case and punctuation. */
export function recKey(department: string, action: string): string {
  const text = action.replace(/\s*\[card:[^\]]+\]/g, "").toLowerCase().replace(/[^a-z0-9]+/g, " ").trim();
  return `${department.toLowerCase()}|${text}`;
}

/** The card's main link: its first source with a URL. */
export function firstSource(c: { sources: { publisher?: string | null; url?: string | null }[] }) {
  return c.sources.find((s) => s.url) ?? null;
}
