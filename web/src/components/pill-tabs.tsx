import Link from "next/link";
import { cn } from "@/lib/utils";

export interface PillTab {
  href: string;
  active: boolean;
  label: React.ReactNode;
  count?: number;
  /** a coloured dot before the label, e.g. a severity colour class */
  dot?: string;
}

/** A row of link pills that filter a list through the URL (so filters survive reloads and sharing). */
export function PillTabs({ label, tabs, className }: { label: string; tabs: PillTab[]; className?: string }) {
  return (
    <div role="tablist" aria-label={label} className={cn("flex flex-wrap gap-1.5", className)}>
      {tabs.map((t) => (
        <Link
          key={t.href}
          href={t.href}
          role="tab"
          aria-selected={t.active}
          className={cn(
            "inline-flex h-8 items-center gap-1.5 rounded-full border px-3 text-sm transition-colors",
            t.active
              ? "border-primary bg-primary text-primary-foreground"
              : "bg-surface text-foreground hover:bg-accent hover:text-accent-foreground",
          )}
        >
          {t.dot && <span className={cn("size-2 rounded-full", t.dot)} aria-hidden />}
          {t.label}
          {t.count != null && <span className="text-xs tabular-nums opacity-70">{t.count}</span>}
        </Link>
      ))}
    </div>
  );
}

/** Builds `/path?a=1&b=2` from the current filters plus a change; empty values are dropped. */
export function hrefWith(path: string, current: Record<string, string | undefined>, patch: Record<string, string | undefined>) {
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries({ ...current, ...patch })) if (v) q.set(k, v);
  const s = q.toString();
  return s ? `${path}?${s}` : path;
}
