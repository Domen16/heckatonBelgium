import { History } from "lucide-react";
import type { SourceDetail } from "@/lib/api/models";
import { Panel } from "@/components/panel";
import { StatusBadge } from "@/components/status-badge";
import { fmtDateTime } from "@/lib/format";

/** The append-only status log: every change with who, when and why. */
export function ApprovalHistory({ history }: { history: SourceDetail["history"] }) {
  return (
    <Panel title="Approval history" icon={History} hint="Append-only: every change records who, when and why.">
      <ol className="relative space-y-3 border-l pl-4">
        {history.map((h, i) => (
          <li key={i} className="relative">
            <span aria-hidden className="absolute top-1.5 -left-[1.3rem] size-2.5 rounded-full border-2 border-background bg-primary" />
            <p className="flex flex-wrap items-center gap-1.5 text-sm">
              {h.old_status && (
                <>
                  <StatusBadge status={h.old_status} /> <span aria-hidden>→</span>
                </>
              )}
              <StatusBadge status={h.new_status} />
              <span className="text-xs text-muted-foreground">
                by <span className="font-medium text-foreground">{h.actor}</span> · {fmtDateTime(h.at)}
              </span>
            </p>
            {h.reason && <p className="mt-0.5 text-sm text-foreground/85">&ldquo;{h.reason}&rdquo;</p>}
          </li>
        ))}
      </ol>
    </Panel>
  );
}
