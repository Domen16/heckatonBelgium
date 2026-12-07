import Link from "next/link";
import { ChevronRight } from "lucide-react";
import { api, toResult, unwrap } from "@/lib/api/server";
import type { IntelCategoryRow } from "@/lib/api/models";
import { Skeleton } from "@/components/ui/skeleton";
import { AREAS } from "@/lib/areas";
import { fmtDate, timeAgo } from "@/lib/format";
import { cn } from "@/lib/utils";

/** The five areas with how much each holds and what is next. Used by the Areas hub and the Overview. */
export async function AreaStrip({ large = false }: { large?: boolean }) {
  const r = await toResult(() => unwrap<IntelCategoryRow[]>(api().GET("/intel/categories")));
  const cats = r.ok ? r.data : [];
  return (
    <ul className={cn("grid gap-3", large ? "sm:grid-cols-2 xl:grid-cols-3" : "grid-cols-2 md:grid-cols-3 xl:grid-cols-5")}>
      {AREAS.map((a) => {
        const mine = cats.filter((c) => a.categories.includes(c.key));
        const count = mine.reduce((s, c) => s + c.count, 0);
        const latest = mine.map((c) => c.latest).filter(Boolean).sort().at(-1);
        const next = mine.map((c) => c.next).filter(Boolean).sort()[0];
        const Icon = a.icon;
        return (
          <li key={a.key}>
            <Link href={a.href} className="flex h-full flex-col rounded-lg border bg-card p-3.5 shadow-xs transition-colors hover:border-primary/50 hover:bg-accent">
              <span className="flex items-center gap-2">
                <span className="grid size-8 shrink-0 place-items-center rounded-md" style={{ background: `color-mix(in oklab, ${a.color} 16%, var(--card))` }}>
                  <Icon className="size-4" style={{ color: a.color }} aria-hidden />
                </span>
                <span className="min-w-0 flex-1 font-semibold">{a.label}</span>
                <ChevronRight className="size-4 text-muted-foreground" aria-hidden />
              </span>
              {large && <span className="mt-2 text-sm text-muted-foreground">{a.blurb}</span>}
              <span className="mt-2 text-xs text-muted-foreground">
                {r.ok ? (
                  <>
                    <span className="font-medium text-foreground tabular-nums">{count}</span> verified items
                    {latest && <> · latest {timeAgo(latest)}</>}
                    {next && <> · next {fmtDate(next)}</>}
                  </>
                ) : (
                  "Open"
                )}
              </span>
            </Link>
          </li>
        );
      })}
    </ul>
  );
}

export function AreaStripSkeleton({ large = false }: { large?: boolean }) {
  return (
    <div className={cn("grid gap-3", large ? "sm:grid-cols-2 xl:grid-cols-3" : "grid-cols-2 md:grid-cols-3 xl:grid-cols-5")}>
      {Array.from({ length: 5 }, (_, i) => (
        <Skeleton key={i} className={cn("rounded-lg", large ? "h-28" : "h-20")} />
      ))}
    </div>
  );
}
