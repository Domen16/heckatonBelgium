import { History } from "lucide-react";
import type { FeedItem } from "@/lib/api/models";
import { SeverityBadge, severityBar } from "@/components/severity-badge";
import { SourceChip } from "@/components/evidence/source-chip";
import { chipFromSource } from "@/lib/domain/evidence";
import { ruleLabel } from "@/lib/domain/rules";
import { fmtRange, timeAgo } from "@/lib/format";
import { cn } from "@/lib/utils";
import { MarkReadButton } from "./feed-buttons";

/** One alert: severity, what happened, when, the correction note if any, and its sources. */
export function FeedCard({ item }: { item: FeedItem }) {
  const isUnread = !item.read_at;
  const headline = item.title ?? ruleLabel(item.rule);
  return (
    <article
      className={cn("relative overflow-hidden rounded-lg border bg-card shadow-xs transition-shadow hover:shadow-sm", !isUnread && "opacity-80")}
      aria-label={`${item.severity} alert: ${headline}`}
    >
      <span aria-hidden className={cn("absolute inset-y-0 left-0 w-1", severityBar(item.severity))} />
      <div className="py-3 pr-3 pl-4 sm:pr-4 sm:pl-5">
        <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted-foreground">
          <SeverityBadge severity={item.severity} />
          <span className="font-medium text-foreground/80">{ruleLabel(item.rule)}</span>
          <span aria-hidden>·</span>
          <span>{item.watch_name}</span>
          <span className="ml-auto flex items-center gap-1.5" title={item.created_at}>
            {isUnread && <span className="size-2 rounded-full bg-primary" aria-label="Unread" />}
            {timeAgo(item.created_at)}
          </span>
        </div>

        <h2 className={cn("mt-1.5 text-[0.95rem] leading-snug", isUnread ? "font-semibold" : "font-medium")}>
          {headline}
          {item.new_value != null && item.unit && (
            <span className="ml-2 font-mono text-sm font-semibold whitespace-nowrap text-foreground/90">
              {item.new_value.toLocaleString("en-GB")} {item.unit}
            </span>
          )}
        </h2>
        <p className="mt-1 text-sm leading-relaxed text-foreground/85">{item.summary}</p>

        {item.supersedes && item.correction_reason && (
          <p className="mt-2 flex items-start gap-1.5 rounded-md bg-info-soft px-2.5 py-1.5 text-xs text-info">
            <History className="mt-px size-3.5 shrink-0" aria-hidden />
            <span>
              <span className="font-semibold">Corrected alert.</span> {item.correction_reason}
            </span>
          </p>
        )}

        <div className="mt-2.5 flex flex-wrap items-center gap-1.5">
          <span className="text-xs text-muted-foreground">{fmtRange(item.happened_from, item.happened_to)}</span>
          {item.sources.map((s) => (
            <SourceChip key={s.id} chip={chipFromSource(s)} />
          ))}
          {isUnread && (
            <div className="ml-auto">
              <MarkReadButton id={item.id} />
            </div>
          )}
        </div>
      </div>
    </article>
  );
}
