import { cn } from "@/lib/utils";

/** Label/value pairs in two columns. Entries with an empty value are left out. */
export function DefinitionList({
  items,
  className,
}: {
  items: [label: string, value: React.ReactNode | null | undefined][];
  className?: string;
}) {
  return (
    <dl className={cn("grid grid-cols-[auto_1fr] gap-x-4 gap-y-1.5 text-sm", className)}>
      {items
        .filter(([, v]) => v != null && v !== "")
        .map(([k, v]) => (
          <div key={k} className="contents">
            <dt className="text-muted-foreground">{k}</dt>
            <dd className="min-w-0 break-words">{v}</dd>
          </div>
        ))}
    </dl>
  );
}
