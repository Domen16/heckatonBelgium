import { Coins, Cpu, ListChecks } from "lucide-react";
import type { Digest } from "@/lib/api/models";
import { digestHeading, periodKind } from "@/lib/domain/digest";
import { fmtDateTime, fmtUsd } from "@/lib/format";

export function DigestHeader({ d }: { d: Digest }) {
  const { title, subtitle } = digestHeading(d);
  return (
    <header className="mb-5">
      <p className="text-xs font-semibold tracking-wide text-primary uppercase">{periodKind(d.period_from, d.period_to)} briefing</p>
      <h1 className="font-heading text-2xl font-semibold tracking-tight">{title}</h1>
      {subtitle && <p className="mt-1 text-sm text-muted-foreground">{subtitle}</p>}
      <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground">
        <span>Written {fmtDateTime(d.created_at)}</span>
        <span className="flex items-center gap-1">
          <ListChecks className="size-3.5" aria-hidden /> {d.change_ids.length} alerts considered
        </span>
        <span className="flex items-center gap-1">
          <Cpu className="size-3.5" aria-hidden /> {d.model}
        </span>
        <span className="flex items-center gap-1">
          <Coins className="size-3.5" aria-hidden /> {fmtUsd(d.cost_usd)}
        </span>
      </div>
    </header>
  );
}
