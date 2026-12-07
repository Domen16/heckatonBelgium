import type { LucideIcon } from "lucide-react";
import { cn } from "@/lib/utils";

/** The titled white card every screen uses for a block of content. */
export function Panel({
  title,
  icon: Icon,
  hint,
  actions,
  className,
  children,
}: {
  title?: React.ReactNode;
  icon?: LucideIcon;
  hint?: React.ReactNode;
  actions?: React.ReactNode;
  className?: string;
  children: React.ReactNode;
}) {
  return (
    <section className={cn("rounded-lg border bg-card p-4 shadow-xs", className)}>
      {(title || actions) && (
        <div className="flex items-start gap-2">
          <div className="min-w-0 flex-1">
            {title && (
              <h2 className="flex items-center gap-2 text-sm font-semibold">
                {Icon && <Icon className="size-4 text-primary" aria-hidden />} {title}
              </h2>
            )}
            {hint && <p className="mt-0.5 text-xs text-muted-foreground">{hint}</p>}
          </div>
          {actions}
        </div>
      )}
      <div className={cn(title && "mt-3")}>{children}</div>
    </section>
  );
}
