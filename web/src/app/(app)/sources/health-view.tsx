import Link from "next/link";
import { HeartPulse } from "lucide-react";
import { api, toResult, unwrap } from "@/lib/api/server";
import type { SourcesHealth } from "@/lib/api/models";
import { ErrorPanel } from "@/components/error-panel";
import { Panel } from "@/components/panel";
import { StatTiles } from "@/components/area/stat-tiles";
import { ToneBadge, type Tone } from "@/components/tone-badge";
import { wikiHref } from "@/lib/wiki-links";
import { fmtDate, timeAgo } from "@/lib/format";

const TONE: Record<string, Tone> = { ok: "success", stale: "warning", failing: "danger", disabled: "neutral", proposed: "info" };
const ORDER = ["failing", "stale", "ok", "proposed", "disabled"];

/** Every source with its latest self-check: problems first, with the reason in plain words. */
export async function HealthView() {
  const r = await toResult(() => unwrap<SourcesHealth>(api().GET("/sources/health")));
  if (!r.ok) return <ErrorPanel title="Could not load source health" message={r.message} />;
  const h = r.data;
  const status = (s: SourcesHealth["sources"][number]) => s.status ?? (s.registry_status === "approved" ? "not checked" : s.registry_status);
  const rows = [...h.sources].sort((a, b) => (ORDER.indexOf(status(a)) + 9) % 9 - ((ORDER.indexOf(status(b)) + 9) % 9) || a.name.localeCompare(b.name));
  const n = (k: string) => h.counts[k] ?? 0;
  const newItems = h.sources.reduce((s, x) => s + (x.new_items_7d ?? 0), 0);

  return (
    <>
      <StatTiles
        stats={[
          { label: "Healthy", value: n("ok"), tone: "success", sub: "collected on schedule" },
          { label: "Need attention", value: n("stale") + n("failing"), tone: n("failing") ? "danger" : n("stale") ? "warning" : "success", sub: `${n("failing")} failing · ${n("stale")} stale` },
          { label: "New items, 7 days", value: newItems.toLocaleString("en-GB"), sub: "across all approved sources" },
          { label: "Last self-check", value: h.checked_at ? timeAgo(h.checked_at) : "never", sub: "by the Sources agent (no model, $0)" },
        ]}
      />
      <Panel title="Source health" icon={HeartPulse} hint="Failing and stale first. The reason is the agent's own check: schedule, last run, live probe, robots.txt and terms.">
        <ul className="divide-y rounded-md border">
          {rows.map((s) => {
            const st = status(s);
            return (
              <li key={s.registry_id} className="px-3 py-2.5 text-sm">
                <div className="flex flex-wrap items-center gap-2">
                  <ToneBadge tone={TONE[st] ?? "neutral"}>{st}</ToneBadge>
                  <Link href={`/sources/${s.registry_id}`} className="font-medium hover:text-primary hover:underline">
                    {s.name}
                  </Link>
                  <span className="text-xs text-muted-foreground">
                    {s.publisher} · {s.schedule}
                  </span>
                  {s.terms_changed && <ToneBadge tone="warning">terms changed</ToneBadge>}
                  <Link href={wikiHref.source(s.registry_id)} className="ml-auto text-xs text-primary hover:underline">
                    Wiki page
                  </Link>
                </div>
                {s.reasons?.length ? <p className="mt-1 text-xs text-muted-foreground">{s.reasons.join(" · ")}</p> : null}
                {s.registry_status === "approved" && (
                  <p className="mt-1 flex flex-wrap gap-x-3 text-xs text-muted-foreground tabular-nums">
                    <span>last run {s.last_run_at ? `${timeAgo(s.last_run_at)} (${s.last_run_status})` : "never"}</span>
                    <span>{s.runs_7d ?? 0} runs in 7 days</span>
                    <span>{s.new_items_7d ?? 0} new · {(s.items_total ?? 0).toLocaleString("en-GB")} stored</span>
                    {s.newest_item_at && <span>newest from {fmtDate(s.newest_item_at)}</span>}
                    {(s.failures_in_row ?? 0) > 0 && <span className="text-danger">{s.failures_in_row} failures in a row</span>}
                  </p>
                )}
              </li>
            );
          })}
        </ul>
      </Panel>
    </>
  );
}
