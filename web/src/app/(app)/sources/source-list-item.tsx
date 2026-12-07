import Link from "next/link";
import { ChevronRight } from "lucide-react";
import type { SourceRow } from "@/lib/api/models";
import { StatusBadge } from "@/components/status-badge";
import { timeAgo } from "@/lib/format";

export function SourceListItem({ s }: { s: SourceRow }) {
  return (
    <Link
      href={`/sources/${s.id}`}
      className="flex items-center gap-3 px-4 py-3 transition-colors hover:bg-accent/60 focus-visible:bg-accent focus-visible:outline-none"
    >
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-2">
          <span className="truncate text-sm font-medium">{s.name}</span>
          <StatusBadge status={s.status} />
        </div>
        <p className="mt-0.5 flex flex-wrap gap-x-2 text-xs text-muted-foreground">
          <span className="font-medium text-foreground/80">{s.publisher}</span>
          <span>{s.type.replace("_", " ")}</span>
          <span>· {s.schedule}</span>
          <span className="truncate">· {s.allowed_domains.join(", ")}</span>
          <span>· owner {s.owner ?? "?"}</span>
          <span>· changed {timeAgo(s.updated_at)}</span>
        </p>
      </div>
      <ChevronRight className="size-4 shrink-0 text-muted-foreground" aria-hidden />
    </Link>
  );
}
