import Link from "next/link";
import { ExternalLink } from "lucide-react";
import type { KgConnected, KgPage, Maybe, Row } from "@/lib/api/kg-models";
import { isUnavailable } from "@/lib/api/kg-models";
import { metricTitle, relationLabel, STATUS_INFO } from "@/lib/domain/kg";
import { fmtDate } from "@/lib/format";
import { safeHttpUrl } from "@/lib/url";
import { ToneBadge } from "@/components/tone-badge";

/** A value the data does not hold. Never estimated. */
export function Unavailable({ reason }: { reason: string }) {
  return (
    <p className="rounded-md border border-dashed px-3 py-2 text-xs text-muted-foreground">
      <span className="font-medium">Unavailable</span>: {reason}.
    </p>
  );
}

const fmtNum = (v: unknown) =>
  typeof v === "number" || (typeof v === "string" && /^-?\d+(\.\d+)?$/.test(v))
    ? Number(v).toLocaleString("en-GB", { maximumFractionDigits: 2 })
    : String(v);
const isDate = (v: unknown) => typeof v === "string" && /^\d{4}-\d{2}-\d{2}/.test(v);
const show = (v: unknown) => (v == null || v === "" ? null : isDate(v) ? fmtDate(String(v)) : Array.isArray(v) ? v.join(", ") : fmtNum(v));
const HIDE = new Set(["url", "quote", "source_id", "chunk_id", "id"]);

const TABLE_HIDE = new Set([...HIDE, "key", "provider"]);

/** Many rows of one shape (a country's grid series): one table, the provider named once. */
function RowTable({ rows }: { rows: Row[] }) {
  const cols = Object.keys(rows[0]).filter((k) => !TABLE_HIDE.has(k) && rows.some((r) => show(r[k]) != null));
  const provider = [...new Set(rows.map((r) => r.provider).filter(Boolean))].join(", ");
  return (
    <div className="overflow-x-auto rounded-md border bg-card shadow-xs">
      <table className="w-full text-xs">
        <thead className="bg-muted text-left">
          <tr>
            {cols.map((c) => (
              <th key={c} className="px-2 py-1.5 font-medium whitespace-nowrap">
                {c.replace(/_/g, " ")}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i} className="border-t">
              {cols.map((c) => (
                <td key={c} className={"px-2 py-1 " + (typeof r[c] === "number" ? "text-right tabular-nums" : "")}>
                  {show(r[c]) ?? "–"}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
      {provider && <p className="border-t px-2 py-1 text-[0.7rem] text-muted-foreground">Source: {provider}</p>}
    </div>
  );
}

/** Rows from a sourced table (financial facts, market statistics, signals): every value with its source link. */
export function Rows({ rows }: { rows: Row[] }) {
  const sameShape = rows.length > 3 && rows.every((r) => !r.quote && !r.url && Object.keys(r).join() === Object.keys(rows[0]).join());
  if (sameShape) return <RowTable rows={rows} />;
  return (
    <ul className="space-y-2">
      {rows.map((r, i) => {
        const href = safeHttpUrl(typeof r.url === "string" ? r.url : null);
        const parts = Object.entries(r).filter(([k, v]) => !HIDE.has(k) && show(v) != null);
        return (
          <li key={i} className="rounded-md border bg-card px-3 py-2 text-sm shadow-xs">
            <p className="flex flex-wrap gap-x-3 gap-y-0.5">
              {parts.map(([k, v]) => (
                <span key={k}>
                  <span className="text-xs text-muted-foreground">{k.replace(/_/g, " ")}</span> <span className="tabular-nums">{show(v)}</span>
                </span>
              ))}
            </p>
            {typeof r.quote === "string" && r.quote && (
              <blockquote className="mt-1 border-l-2 border-primary/40 pl-2 text-xs text-foreground/80 italic">&ldquo;{r.quote}&rdquo;</blockquote>
            )}
            {href && (
              <a href={href} target="_blank" rel="noopener noreferrer" className="mt-1 inline-flex items-center gap-1 text-xs text-primary hover:underline">
                Source <ExternalLink className="size-3" aria-hidden />
              </a>
            )}
          </li>
        );
      })}
    </ul>
  );
}

export function MaybeRows({ v }: { v: Maybe<Row[] | Row> | undefined }) {
  if (!v) return null;
  if (isUnavailable(v)) return <Unavailable reason={v.reason} />;
  return <Rows rows={Array.isArray(v) ? v : [v]} />;
}

/** Key figures: which ones depends on the type (operators: finances, outages; markets and countries: prices ...). */
export function Metrics({ page }: { page: KgPage }) {
  const entries = Object.entries(page.metrics);
  if (!entries.length) return <Unavailable reason="no figure is tracked for this kind of entity" />;
  return (
    <div className="space-y-4">
      {entries.map(([k, v]) => (
        <div key={k}>
          <h3 className="mb-1.5 text-sm font-semibold">{metricTitle(k)}</h3>
          <MaybeRows v={v} />
        </div>
      ))}
    </div>
  );
}

const LEVEL_TONE = { self: "info", direct: "success", close: "info", indirect: "neutral", none: "neutral" } as const;

export function Relevance({ page }: { page: KgPage }) {
  const r = page.relevance_to_elia;
  return (
    <div className="space-y-2 text-sm">
      <p className="flex flex-wrap items-center gap-2">
        <ToneBadge tone={LEVEL_TONE[r.level]}>{r.level === "none" ? "no link yet" : r.level}</ToneBadge>
        {r.statement}
      </p>
      {r.path.length > 2 && (
        <p className="text-xs text-muted-foreground">
          Chain:{" "}
          {r.path.map((p, i) => (
            <span key={p.id}>
              {i > 0 && " → "}
              <Link href={`/wiki/${p.id}`} className="text-primary hover:underline">
                {p.name}
              </Link>
            </span>
          ))}
          . Each step is a verified fact;{" "}
          <Link href={`/graph?tab=explore&entity=${page.id}&hops=${Math.min(3, r.path.length - 1)}`} className="text-primary hover:underline">
            see them in the graph
          </Link>
          .
        </p>
      )}
      {r.topics.length > 0 && (
        <p className="text-xs text-muted-foreground">
          Topics of its sources:{" "}
          {r.topics.map((t, i) => (
            <span key={t.key}>
              {i > 0 && ", "}
              <Link href={`/wiki/topic/${t.key}`} className="text-primary hover:underline">
                {t.name}
              </Link>{" "}
              ({t.documents})
            </span>
          ))}
        </p>
      )}
      <p className="text-xs text-muted-foreground">Computed from the verified graph only, no model; it says how close, not how important.</p>
    </div>
  );
}

/** Connected entities, grouped by what links them. */
export function Connected({ items }: { items: KgConnected[] }) {
  if (!items.length) return <Unavailable reason="no verified line links it to another entity" />;
  const groups = new Map<string, KgConnected[]>();
  for (const c of items) for (const rt of c.relation_types) groups.set(rt, [...(groups.get(rt) ?? []), c]);
  return (
    <div className="grid gap-3 sm:grid-cols-2">
      {[...groups.entries()].map(([rt, cs]) => (
        <div key={rt}>
          <h3 className="mb-1 text-xs font-semibold tracking-wide text-muted-foreground uppercase">{relationLabel(rt)}</h3>
          <ul className="space-y-0.5 text-sm">
            {cs.slice(0, 15).map((c) => (
              <li key={c.id} className="flex items-baseline gap-2">
                <Link href={`/wiki/${c.id}`} className="min-w-0 truncate text-primary hover:underline">
                  {c.name}
                </Link>
                <span className="shrink-0 text-xs text-muted-foreground">
                  {c.type.replace(/_/g, " ")} · {c.facts} fact{c.facts === 1 ? "" : "s"}
                </span>
              </li>
            ))}
            {cs.length > 15 && <li className="text-xs text-muted-foreground">and {cs.length - 15} more</li>}
          </ul>
        </div>
      ))}
    </div>
  );
}

export function RecentEvents({ page }: { page: KgPage }) {
  const v = page.recent_events;
  if (isUnavailable(v)) return <Unavailable reason={v.reason} />;
  return (
    <ul className="space-y-2 text-sm">
      {v.map((l) => (
        <li key={l.id} className="flex gap-3">
          <span className="w-24 shrink-0 text-xs text-muted-foreground tabular-nums">{fmtDate(l.happened_at ?? l.published_at ?? "")}</span>
          <span className="min-w-0">
            {relationLabel(l.relation_type)}{" "}
            {l.other.id ? (
              <Link href={`/wiki/${l.other.id}`} className="text-primary hover:underline">
                {l.other.name}
              </Link>
            ) : (
              l.other.name
            )}
            {l.quote && <span className="block text-xs text-foreground/70 italic">&ldquo;{l.quote}&rdquo;</span>}
            <span className="text-xs text-muted-foreground" title={STATUS_INFO[l.status].help}>
              {STATUS_INFO[l.status].label} · {l.citation.label}
            </span>
          </span>
        </li>
      ))}
    </ul>
  );
}

export function Projects({ page }: { page: KgPage }) {
  return (
    <div className="space-y-3">
      {isUnavailable(page.projects.linked) ? <Unavailable reason={page.projects.linked.reason} /> : <Connected items={page.projects.linked} />}
      {page.projects.tenders && (
        <div>
          <h3 className="mb-1.5 text-sm font-semibold">Tenders (TED)</h3>
          <MaybeRows v={page.projects.tenders} />
        </div>
      )}
    </div>
  );
}

export function History({ page }: { page: KgPage }) {
  const h = page.history;
  if (isUnavailable(h)) return <Unavailable reason={h.reason} />;
  return (
    <ol className="space-y-1 text-xs">
      {h.map((v) => (
        <li key={v.version}>
          <span className="font-medium">v{v.version}</span> · {fmtDate(v.at)} · {v.summary}
        </li>
      ))}
      <li className="text-muted-foreground">The page itself is rebuilt from verified data on every visit; a version is recorded when its facts change.</li>
    </ol>
  );
}
