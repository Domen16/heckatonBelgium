import Link from "next/link";
import { ChevronRight, ShieldAlert, ShieldCheck } from "lucide-react";
import type { DigestSummary } from "@/lib/api/models";
import { periodKind } from "@/lib/domain/digest";
import { fmtDateTime, fmtShortDate, fmtUsd, timeAgo } from "@/lib/format";

/** Column template shared by the header and every row, so they always line up. */
export const DIGEST_COLUMNS = "sm:grid-cols-[1fr_7rem_3.5rem_7rem_4.5rem_1.5rem]";

export function DigestListHeader() {
  return (
    <div className={`hidden gap-3 border-b bg-muted/40 px-4 py-2 text-xs font-medium text-muted-foreground sm:grid ${DIGEST_COLUMNS}`}>
      <span>Digest</span>
      <span>Period</span>
      <span className="text-right">Items</span>
      <span className="text-right">Checks</span>
      <span className="text-right">Cost</span>
      <span />
    </div>
  );
}

/** A table row on desktop, a compact two-line card on phones. */
export function DigestRow({ d, watchName }: { d: DigestSummary; watchName?: string }) {
  const kind = periodKind(d.period_from, d.period_to);
  return (
    <Link
      href={`/digests/${d.id}`}
      className={`grid grid-cols-[1fr_auto] items-center gap-x-3 gap-y-1 px-4 py-3 transition-colors hover:bg-accent/60 focus-visible:bg-accent focus-visible:outline-none ${DIGEST_COLUMNS}`}
    >
      <span className="min-w-0">
        <span className="block truncate text-sm font-medium">
          {watchName || "Digest"} <span className="font-normal text-muted-foreground">#{d.id}</span>
        </span>
        <span className="block text-xs text-muted-foreground" title={fmtDateTime(d.created_at)}>
          Written {timeAgo(d.created_at)}
        </span>
      </span>
      <ChevronRight className="size-4 text-muted-foreground sm:order-last" aria-hidden />
      <span className="text-xs text-muted-foreground sm:text-sm sm:text-foreground">
        {kind}
        <span className="hidden text-xs text-muted-foreground sm:block">
          {kind === "All time" ? `to ${fmtShortDate(d.period_to)}` : `${fmtShortDate(d.period_from)} – ${fmtShortDate(d.period_to)}`}
        </span>
      </span>
      <span className="col-span-2 flex flex-wrap gap-x-3 text-xs text-muted-foreground sm:contents sm:text-sm">
        <span className="sm:text-right sm:text-foreground">
          {d.items}
          <span className="sm:hidden"> items</span>
        </span>
        <span className="flex items-center gap-1 whitespace-nowrap sm:justify-end">
          {d.removed ? (
            <>
              <ShieldAlert className="size-3.5 text-warning" aria-hidden /> {d.removed} removed
            </>
          ) : (
            <>
              <ShieldCheck className="size-3.5 text-success" aria-hidden /> clean
            </>
          )}
        </span>
        <span className="tabular-nums sm:text-right">{fmtUsd(d.cost_usd)}</span>
      </span>
    </Link>
  );
}
