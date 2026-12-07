import Link from "next/link";
import type { LucideIcon } from "lucide-react";
import { cn } from "@/lib/utils";

export interface UnderlineTab {
  href: string;
  label: string;
  icon?: LucideIcon;
  active: boolean;
}

/** Page-level views as links with an underline (scrolls sideways on phones). */
export function UnderlineTabs({ label, tabs }: { label: string; tabs: UnderlineTab[] }) {
  return (
    <nav aria-label={label} className="mb-4 flex gap-1 overflow-x-auto overflow-y-hidden border-b [scrollbar-width:none]">
      {tabs.map((t) => (
        <Link
          key={t.href}
          href={t.href}
          aria-current={t.active ? "page" : undefined}
          className={cn(
            "-mb-px flex items-center gap-1.5 border-b-2 px-3 py-2 text-sm whitespace-nowrap",
            t.active ? "border-primary font-semibold text-foreground" : "border-transparent text-muted-foreground hover:text-foreground",
          )}
        >
          {t.icon && <t.icon className="size-4" aria-hidden />} {t.label}
        </Link>
      ))}
    </nav>
  );
}
