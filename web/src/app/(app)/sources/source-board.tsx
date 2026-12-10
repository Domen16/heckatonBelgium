import Link from "next/link";
import { Building2, ChartColumnBig, Newspaper, Scale } from "lucide-react";
import type { LucideIcon } from "lucide-react";
import type { SourceRow, SourceStatus } from "@/lib/api/models";
import { StatusBadge } from "@/components/status-badge";
import { timeAgo } from "@/lib/format";

type Group = NonNullable<SourceRow["collect_group"]>;
const GROUPS: { key: Group; label: string; hint: string; icon: LucideIcon }[] = [
  { key: "market", label: "Market data", hint: "Prices, volumes, generation, outages, weather", icon: ChartColumnBig },
  { key: "regulation", label: "Regulation", hint: "Regulators, legislators and public bodies", icon: Scale },
  { key: "companies", label: "Companies", hint: "TSOs, DSOs, grid and gas companies, tenders", icon: Building2 },
  { key: "news", label: "News", hint: "Trade press and industry associations", icon: Newspaper },
];
const ORDER: Record<SourceStatus, number> = { proposed: 0, approved: 1, disabled: 2, rejected: 3 };

function fallbackGroup(s: SourceRow): Group {
  return s.type === "custom" ? "market" : "news";
}

/** The registry as four columns, one per collect group (the same groups `collect market|regulation|...` uses). */
export function SourceBoard({ sources }: { sources: SourceRow[] }) {
  return (
    <div className="grid items-start gap-4 lg:grid-cols-2 xl:grid-cols-4">
      {GROUPS.map((g) => {
        const list = sources
          .filter((s) => (s.collect_group ?? fallbackGroup(s)) === g.key)
          .sort((a, b) => ORDER[a.status] - ORDER[b.status] || a.name.localeCompare(b.name));
        const approved = list.filter((s) => s.status === "approved").length;
        const Icon = g.icon;
        return (
          <section key={g.key} className="overflow-hidden rounded-lg border bg-card shadow-xs">
            <header className="border-b bg-surface px-3 py-2.5">
              <h2 className="flex items-center gap-2 text-sm font-semibold">
                <Icon className="size-4 text-primary" aria-hidden /> {g.label}
                <span className="ml-auto text-xs font-normal text-muted-foreground tabular-nums">
                  {approved} approved{list.length > approved ? ` · ${list.length - approved} other` : ""}
                </span>
              </h2>
              <p className="mt-0.5 text-xs text-muted-foreground">{g.hint}</p>
            </header>
            {list.length === 0 ? (
              <p className="px-3 py-6 text-center text-xs text-muted-foreground">No sources here.</p>
            ) : (
              <ul className="divide-y">
                {list.map((s) => (
                  <li key={s.id}>
                    <Link
                      href={`/sources/${s.id}`}
                      className="block px-3 py-2 transition-colors hover:bg-accent/60 focus-visible:bg-accent focus-visible:outline-none"
                      title={`${s.allowed_domains.join(", ")} · owner ${s.owner ?? "?"} · changed ${timeAgo(s.updated_at)}`}
                    >
                      <span className="flex items-start gap-2">
                        <span className="min-w-0 flex-1 text-sm leading-snug font-medium">{s.name}</span>
                        {s.status !== "approved" && <StatusBadge status={s.status} />}
                      </span>
                      <span className="mt-0.5 block text-xs text-muted-foreground">
                        {s.publisher} · {s.type.replace("_", " ")} · {s.schedule}
                      </span>
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </section>
        );
      })}
    </div>
  );
}
