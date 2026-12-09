import Link from "next/link";
import { ChevronRight, Newspaper } from "lucide-react";
import { OFFICIAL_GROUPS } from "@/lib/official-sources";
import { Skeleton } from "@/components/ui/skeleton";
import { loadOfficial } from "./data";
import { DocLine } from "./parts";

/** Overview strip: the newest items from the mentors' official sources, grouped as they named them. */
export async function OfficialLatest() {
  const data = await loadOfficial(3);
  const groupOf = new Map<number, string>();
  for (const g of OFFICIAL_GROUPS) for (const p of g.publishers) for (const id of p.registry) groupOf.set(id, g.label);
  const byGroup = OFFICIAL_GROUPS.map((g) => ({
    g,
    docs: data.latest.filter((d) => d.registry_id != null && groupOf.get(d.registry_id) === g.label).slice(0, 3),
  }));

  return (
    <section className="rounded-lg border border-primary/30 bg-card p-4 shadow-xs">
      <div className="flex items-start gap-2">
        <div className="min-w-0 flex-1">
          <h2 className="flex items-center gap-2 text-sm font-semibold">
            <Newspaper className="size-4 text-primary" aria-hidden /> Official sources: newsletters and press releases
          </h2>
          <p className="mt-0.5 text-xs text-muted-foreground">European bodies, regulators, DSOs, TSOs and Fluxys, newest first.</p>
        </div>
        <Link href="/official" className="inline-flex shrink-0 items-center gap-0.5 text-sm text-primary hover:underline">
          All official sources <ChevronRight className="size-4" aria-hidden />
        </Link>
      </div>
      <div className="mt-3 grid gap-x-6 gap-y-3 md:grid-cols-2 xl:grid-cols-3">
        {byGroup.map(({ g, docs }) => (
          <div key={g.key} className="min-w-0">
            <Link href={`/official#${g.key}`} className="flex items-center gap-1.5 text-xs font-semibold text-muted-foreground hover:text-foreground">
              <g.icon className="size-3.5" aria-hidden /> {g.label}
            </Link>
            {docs.length ? (
              <ul className="divide-y">
                {docs.map((d) => (
                  <DocLine key={d.id} d={d} showPublisher />
                ))}
              </ul>
            ) : (
              <p className="py-1.5 text-sm text-muted-foreground">Nothing collected yet.</p>
            )}
          </div>
        ))}
      </div>
    </section>
  );
}

export function OfficialLatestSkeleton() {
  return <Skeleton className="h-56 rounded-lg" />;
}
