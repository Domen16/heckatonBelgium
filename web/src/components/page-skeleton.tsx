import { Skeleton } from "@/components/ui/skeleton";

/** Loading placeholder shaped like a page: title, description, optional toolbar, then blocks. */
export function PageSkeleton({
  label = "Loading",
  toolbar = false,
  rows = 4,
  rowClass = "h-24",
}: {
  label?: string;
  toolbar?: boolean;
  rows?: number;
  rowClass?: string;
}) {
  return (
    <div aria-busy="true" aria-label={label}>
      <Skeleton className="mb-2 h-8 w-40" />
      <Skeleton className="mb-6 h-4 w-96 max-w-full" />
      {toolbar && (
        <div className="mb-4 flex gap-2">
          {[0, 1, 2, 3].map((i) => (
            <Skeleton key={i} className="h-8 w-20 rounded-full" />
          ))}
        </div>
      )}
      <div className="space-y-3">
        {Array.from({ length: rows }, (_, i) => (
          <Skeleton key={i} className={`${rowClass} w-full rounded-lg`} />
        ))}
      </div>
    </div>
  );
}
