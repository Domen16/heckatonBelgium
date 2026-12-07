import { GitMerge } from "lucide-react";
import { api, toResult, unwrap } from "@/lib/api/server";
import type { MergeLogRow } from "@/lib/api/models";
import { EmptyState } from "@/components/empty-state";
import { ErrorPanel } from "@/components/error-panel";
import { ToneBadge } from "@/components/tone-badge";
import { fmtDateTime, timeAgo } from "@/lib/format";
import { UndoMergeButton } from "../resolver-buttons";

/** Every merge and undo, newest first. Nothing is overwritten: an undo is another row. */
export async function MergesTab({ canUndo }: { canUndo: boolean }) {
  const r = await toResult(() => unwrap<MergeLogRow[]>(api().GET("/graph/resolver/merges", { params: { query: { limit: 200 } } })));
  if (!r.ok) return <ErrorPanel title="Could not load the merge log" message={r.message} />;
  if (!r.data.length) return <EmptyState icon={GitMerge} title="No merges yet" />;
  return (
    <>
      <p className="mb-3 text-sm text-muted-foreground">Nothing is overwritten: a merge is a row, and an undo is another row.</p>
      <ul className="divide-y rounded-lg border bg-card shadow-xs">
        {r.data.map((m) => (
          <li key={m.id} className="flex flex-wrap items-center gap-x-3 gap-y-1 px-4 py-3 text-sm">
            <ToneBadge tone={m.action === "merge" ? "info" : "neutral"}>{m.action}</ToneBadge>
            <span className="min-w-0 flex-1">
              &ldquo;{m.from_name}&rdquo; → &ldquo;{m.into_name}&rdquo;
              <span className="block text-xs text-muted-foreground">
                {m.actor} · {m.method}
                {m.score != null && ` · ${Math.round(m.score * 100)}%`} · <span title={fmtDateTime(m.at)}>{timeAgo(m.at)}</span>
                {m.reason && ` · ${m.reason}`}
              </span>
            </span>
            {m.action === "merge" && !m.in_force && <span className="text-xs text-muted-foreground">undone</span>}
            {canUndo && m.in_force && <UndoMergeButton id={m.id} from={m.from_name} into={m.into_name} />}
          </li>
        ))}
      </ul>
    </>
  );
}
