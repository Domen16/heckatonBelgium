import { ExternalLink, Database, FileText, Sigma } from "lucide-react";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { cn } from "@/lib/utils";
import { fmtDate, fmtDateTime } from "@/lib/format";
import { safeHttpUrl } from "@/lib/url";
import type { ChipData } from "@/lib/domain/evidence";

const ICON = { claim: Sigma, source: Database, doc: FileText } as const;

/** publisher · date · link, with the full label and all three dates on hover. */
export function SourceChip({ chip, className }: { chip: ChipData; className?: string }) {
  const href = safeHttpUrl(chip.url);
  const Icon = ICON[chip.kind];
  const body = (
    <>
      <Icon className="size-3 shrink-0 opacity-70" aria-hidden />
      <span className="max-w-[10rem] truncate font-medium">{chip.publisher}</span>
      {chip.date && (
        <>
          <span aria-hidden className="opacity-50">·</span>
          <span className="whitespace-nowrap">{fmtDate(chip.date)}</span>
        </>
      )}
      {href && <ExternalLink className="size-3 shrink-0 opacity-70" aria-hidden />}
    </>
  );
  const cls = cn(
    "inline-flex h-6 max-w-full items-center gap-1 rounded-md border bg-surface px-1.5 align-middle text-[0.75rem] text-muted-foreground transition-colors",
    href && "hover:border-primary/50 hover:bg-accent hover:text-accent-foreground focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none",
    className,
  );

  return (
    <Tooltip>
      <TooltipTrigger asChild>
        {href ? (
          <a href={href} target="_blank" rel="noopener noreferrer" className={cls} aria-label={`Source: ${chip.label} (opens in a new tab)`}>
            {body}
          </a>
        ) : (
          <span className={cls} tabIndex={0} aria-label={`Source: ${chip.label}`}>
            {body}
          </span>
        )}
      </TooltipTrigger>
      <TooltipContent className="max-w-xs">
        <p className="font-medium">{chip.label}</p>
        <dl className="mt-1 grid grid-cols-[auto_1fr] gap-x-2 text-[0.7rem] opacity-90">
          {chip.dates
            .filter((d) => d.value)
            .map((d) => (
              <div key={d.label} className="contents">
                <dt>{d.label}</dt>
                <dd>{fmtDateTime(d.value)}</dd>
              </div>
            ))}
        </dl>
      </TooltipContent>
    </Tooltip>
  );
}
