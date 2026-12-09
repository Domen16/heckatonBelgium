import { api, toResult, unwrap } from "@/lib/api/server";
import type { DocumentRow, SourceRow, SourceStatus } from "@/lib/api/models";
import { OFFICIAL_REGISTRY_IDS } from "@/lib/official-sources";

export interface OfficialData {
  status: Map<number, SourceStatus>;
  docs: Map<number, DocumentRow[]>;
  /** newest first, across every official registry row */
  latest: DocumentRow[];
  /** documents dated in the last 30 days */
  recent30: number;
  /** /sources failed: statuses unknown */
  sourcesError: string | null;
}

const newest = (a: DocumentRow, b: DocumentRow) => (b.published_at ?? b.fetched_at).localeCompare(a.published_at ?? a.fetched_at);

/** Registry status of every official row, and its newest documents (GET /sources, GET /documents?registry_id=). */
export async function loadOfficial(perSource = 4): Promise<OfficialData> {
  const ids = [...new Set(OFFICIAL_REGISTRY_IDS)];
  const [src, ...docLists] = await Promise.all([
    toResult(() => unwrap<SourceRow[]>(api().GET("/sources"))),
    ...ids.map((id) =>
      toResult(() => unwrap<DocumentRow[]>(api().GET("/documents", { params: { query: { registry_id: id, limit: perSource } } }))),
    ),
  ]);
  const status = new Map<number, SourceStatus>();
  if (src.ok) for (const s of src.data) status.set(s.id, s.status);
  const docs = new Map<number, DocumentRow[]>();
  ids.forEach((id, i) => {
    const r = docLists[i];
    docs.set(id, r.ok ? [...r.data].sort(newest) : []);
  });
  const latest = [...docs.values()].flat().sort(newest);
  const monthAgo = new Date(Date.now() - 30 * 864e5).toISOString();
  const recent30 = latest.filter((d) => docDate(d) >= monthAgo).length;
  return { status, docs, latest, recent30, sourcesError: src.ok ? null : src.message };
}

export function docDate(d: DocumentRow): string {
  return d.published_at ?? d.fetched_at;
}
