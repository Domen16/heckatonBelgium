import { Activity } from "lucide-react";
import type { SourceDetail } from "@/lib/api/models";
import { Panel } from "@/components/panel";
import { ToneBadge, type Tone } from "@/components/tone-badge";
import { fmtDateTime, timeAgo } from "@/lib/format";

const RUN_TONE: Record<string, Tone> = { ok: "success", refused: "warning" };

export function CollectorRuns({ runs }: { runs: SourceDetail["runs"] }) {
  return (
    <Panel title="Collector runs" icon={Activity} hint="The last 20 runs. A source that is not approved is refused.">
      {runs.length === 0 ? (
        <p className="text-sm text-muted-foreground">Never run yet.</p>
      ) : (
        <ul className="divide-y text-sm">
          {runs.map((r, i) => (
            <li key={i} className="flex flex-wrap items-center gap-x-3 gap-y-0.5 py-2">
              <ToneBadge tone={RUN_TONE[r.status] ?? "danger"}>{r.status}</ToneBadge>
              <span className="text-xs text-muted-foreground" title={fmtDateTime(r.started_at)}>
                {timeAgo(r.started_at)}
              </span>
              <span className="text-xs">
                {r.items_new} new · {r.items_unchanged} unchanged
              </span>
              {r.error && <span className="w-full text-xs text-muted-foreground">{r.error}</span>}
            </li>
          ))}
        </ul>
      )}
    </Panel>
  );
}
