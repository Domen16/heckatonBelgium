import Link from "next/link";
import { Gauge } from "lucide-react";
import { api, toResult, unwrap } from "@/lib/api/server";
import type { KgCheck, KgQuality } from "@/lib/api/kg-models";
import { EmptyState } from "@/components/empty-state";
import { ErrorPanel } from "@/components/error-panel";
import { ToneBadge, type Tone } from "@/components/tone-badge";
import { fmtDate } from "@/lib/format";

const SEVERITY: Record<KgCheck["severity"], Tone> = { high: "danger", medium: "warning", low: "neutral", info: "info" };

function Delta({ now, then, label }: { now: number; then: number | null; label: string }) {
  if (then == null) return null;
  const d = now - then;
  // fewer problems is better, so a drop is green
  const tone = d < 0 ? "text-success" : d > 0 ? "text-danger" : "text-muted-foreground";
  return (
    <span className={`text-xs tabular-nums ${tone}`} title={`${label}: ${then}`}>
      {d === 0 ? "±0" : d > 0 ? `+${d}` : d} <span className="text-muted-foreground">vs {label}</span>
    </span>
  );
}

/** One item of a check, linked to the entity's wiki page when it names one. */
function Item({ it }: { it: Record<string, unknown> }) {
  const id = typeof it.id === "number" ? it.id : null;
  const label = String(it.name ?? it.line ?? it.pair ?? it.canonical_key ?? it.text ?? "");
  const why = (it.issue ?? it.reason ?? it.verdict ?? it.problem ?? it.latest ?? it.would_be) as string | undefined;
  const ents = Array.isArray(it.entities) ? (it.entities as { id: number; name: string; kind: string }[]) : null;
  return (
    <li className="text-xs leading-snug">
      {ents ? (
        <>
          <code>{String(it.canonical_key)}</code>:{" "}
          {ents.map((e, i) => (
            <span key={e.id}>
              {i > 0 && ", "}
              <Link href={`/wiki/${e.id}`} className="text-primary hover:underline">
                {e.name}
              </Link>{" "}
              <span className="text-muted-foreground">({e.kind})</span>
            </span>
          ))}
        </>
      ) : id ? (
        <Link href={`/wiki/${id}`} className="text-primary hover:underline">
          {label}
        </Link>
      ) : (
        <span>{label}</span>
      )}
      {why && <span className="text-muted-foreground"> · {why}</span>}
    </li>
  );
}

/** Graph quality: deterministic checks, run by `python -m agent graph check`; each run is kept, so we see trends. */
export async function QualityTab() {
  const r = await toResult(() => unwrap<KgQuality>(api().GET("/kg/quality")));
  if (!r.ok) return <ErrorPanel title="Could not load graph quality" message={r.message} />;
  const q = r.data;
  if (!q.latest) return <EmptyState icon={Gauge} title="No quality run yet">{q.note}</EmptyState>;
  const t = q.latest.totals as Record<string, number | Record<string, number>>;
  return (
    <div className="space-y-4">
      <p className="text-sm text-muted-foreground">
        Run {q.latest.id}
        {q.latest.label && <> ({q.latest.label})</>}, {fmtDate(q.latest.at)}. Code only, no model: each check is a query and a
        rule. Fixing what it finds that merges, retypes or deletes needs an approver (Review queue).
      </p>
      <dl className="grid grid-cols-2 gap-3 sm:grid-cols-5">
        {(["entities", "visible_lines", "flagged", "classified", "open_review_queue"] as const).map((k) => (
          <div key={k} className="rounded-lg border bg-card p-3 shadow-xs">
            <dt className="text-xs text-muted-foreground">{k.replace(/_/g, " ")}</dt>
            <dd className="text-xl font-semibold tabular-nums">{String(t[k] ?? "–")}</dd>
          </div>
        ))}
      </dl>
      <ul className="space-y-2">
        {q.latest.checks.map((c) => (
          <li key={c.key} className="rounded-lg border bg-card shadow-xs">
            <details>
              <summary className="flex cursor-pointer flex-wrap items-center gap-2 px-4 py-3">
                <ToneBadge tone={c.count ? SEVERITY[c.severity] : "success"}>{c.count ? c.severity : "ok"}</ToneBadge>
                <span className="font-medium">{c.title}</span>
                <span className="ml-auto flex items-center gap-3">
                  <Delta now={c.count} then={c.previous} label="previous run" />
                  <Delta now={c.count} then={c.baseline} label="baseline" />
                  <span className="text-lg font-semibold tabular-nums">{c.count}</span>
                </span>
              </summary>
              <div className="border-t px-4 py-3">
                <p className="mb-2 text-xs text-muted-foreground">{c.explain}</p>
                {c.items.length ? (
                  <ul className="space-y-1">
                    {c.items.map((it, i) => (
                      <Item key={i} it={it} />
                    ))}
                    {c.count > c.items.length && <li className="text-xs text-muted-foreground">and {c.count - c.items.length} more</li>}
                  </ul>
                ) : (
                  <p className="text-xs text-success">Nothing found.</p>
                )}
              </div>
            </details>
          </li>
        ))}
      </ul>
      <section>
        <h2 className="mb-2 text-sm font-semibold">Every run</h2>
        <div className="overflow-x-auto rounded-lg border bg-card">
          <table className="w-full text-xs">
            <thead className="bg-muted text-left">
              <tr>
                <th className="px-2 py-1.5">Run</th>
                <th className="px-2 py-1.5">When</th>
                {q.latest.checks.map((c) => (
                  <th key={c.key} className="px-2 py-1.5 font-normal" title={c.title}>
                    {c.title.split(" ")[0]}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {[...q.history].reverse().map((h) => (
                <tr key={h.id} className="border-t">
                  <td className="px-2 py-1.5" title={h.label ?? ""}>
                    {h.id}
                    {h.label && <span className="block max-w-48 truncate text-muted-foreground">{h.label}</span>}
                  </td>
                  <td className="px-2 py-1.5 whitespace-nowrap">{fmtDate(h.at)}</td>
                  {q.latest!.checks.map((c) => (
                    <td key={c.key} className="px-2 py-1.5 tabular-nums">
                      {h.metrics[c.key] ?? "–"}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
