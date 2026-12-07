import type { SearchHit, SearchType } from "@/lib/api/models";

/** Where each kind of thing lives in the wiki. One place, so every page links the same way. */
export const wikiHref = {
  entity: (id: number | string) => `/wiki/${id}`,
  document: (id: number | string) => `/wiki/doc/${id}`,
  topic: (key: string) => `/wiki/topic/${encodeURIComponent(key)}`,
  series: (key: string) => `/wiki/market/${encodeURIComponent(key)}`,
  source: (id: number | string) => `/wiki/source/${id}`,
  alert: (id: number | string) => `/wiki/alert/${id}`,
};

/** A search hit's page. A technology signal opens the document it was read from. */
export function hitHref(h: SearchHit): string {
  if (h.type === "tech") return h.source_id ? wikiHref.document(h.source_id) : "/wiki";
  return wikiHref[h.type](h.id);
}

export const TYPE_LABEL: Record<SearchType, { one: string; many: string }> = {
  entity: { one: "Entity", many: "Entities" },
  document: { one: "Document", many: "Documents" },
  topic: { one: "Topic", many: "Topics" },
  series: { one: "Market series", many: "Market series" },
  source: { one: "Source", many: "Sources" },
  alert: { one: "Alert", many: "Alerts" },
  tech: { one: "Tech signal", many: "Technology signals" },
};

/** "a [[b]] c" -> [{text:"a "}, {text:"b", hit:true}, {text:" c"}] for rendering <mark>. */
export function splitHighlights(s: string | null | undefined): { text: string; hit: boolean }[] {
  if (!s) return [];
  const out: { text: string; hit: boolean }[] = [];
  const re = /\[\[([\s\S]*?)\]\]/g;
  let last = 0;
  for (let m = re.exec(s); m; m = re.exec(s)) {
    if (m.index > last) out.push({ text: s.slice(last, m.index), hit: false });
    out.push({ text: m[1], hit: true });
    last = m.index + m[0].length;
  }
  if (last < s.length) out.push({ text: s.slice(last), hit: false });
  return out;
}
