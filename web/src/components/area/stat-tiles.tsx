import Link from "next/link";
import { cn } from "@/lib/utils";

export interface Stat {
  label: string;
  value: React.ReactNode;
  /** small line under the number: unit, comparison or context */
  sub?: React.ReactNode;
  /** colours only the small marker, never the number (status is not a series colour) */
  tone?: "danger" | "warning" | "success" | "info";
  href?: string;
}

const DOT = { danger: "bg-danger", warning: "bg-warning", success: "bg-success", info: "bg-info" };

/** The headline numbers of an area: 2 to 4 tiles, read first. */
export function StatTiles({ stats }: { stats: Stat[] }) {
  return (
    <div className="mb-5 grid grid-cols-2 gap-3 lg:grid-cols-4">
      {stats.map((s) => {
        const body = (
          <>
            <p className="flex items-center gap-1.5 text-xs text-muted-foreground">
              {s.tone && <span className={cn("size-2 rounded-full", DOT[s.tone])} aria-hidden />}
              {s.label}
            </p>
            <p className="mt-1 text-2xl font-semibold tracking-tight tabular-nums">{s.value}</p>
            {s.sub && <p className="mt-0.5 text-xs text-muted-foreground">{s.sub}</p>}
          </>
        );
        const cls = "rounded-lg border bg-card p-3.5 shadow-xs";
        return s.href ? (
          <Link key={s.label} href={s.href} className={cn(cls, "transition-colors hover:border-primary/50 hover:bg-accent")}>
            {body}
          </Link>
        ) : (
          <div key={s.label} className={cls}>
            {body}
          </div>
        );
      })}
    </div>
  );
}
