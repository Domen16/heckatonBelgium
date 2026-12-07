"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { MoreHorizontal } from "lucide-react";
import { cn } from "@/lib/utils";
import { NAV, NAV_GROUPS, type NavBadge, type NavItem } from "@/lib/nav";
import { Sheet, SheetContent, SheetTitle, SheetTrigger } from "@/components/ui/sheet";

export type BadgeCounts = Partial<Record<NavBadge, number>>;

function useActive() {
  const path = usePathname();
  return (href: string) => path === href || path.startsWith(href + "/");
}

function CountBadge({ n, className }: { n: number | undefined; className?: string }) {
  if (!n) return null;
  return (
    <span className={cn("ml-auto inline-flex h-5 min-w-5 items-center justify-center rounded-full bg-primary px-1.5 text-[0.7rem] font-semibold text-primary-foreground tabular-nums", className)}>
      {n > 99 ? "99+" : n}
    </span>
  );
}

function NavLink({ n, active, count }: { n: NavItem; active: boolean; count?: number }) {
  const Icon = n.icon;
  return (
    <Link
      href={n.href}
      aria-current={active ? "page" : undefined}
      className={cn(
        "flex h-9 items-center gap-3 rounded-lg px-3 text-sm text-sidebar-foreground transition-colors hover:bg-muted focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none",
        active && "bg-sidebar-accent font-semibold text-sidebar-accent-foreground hover:bg-sidebar-accent",
      )}
    >
      <Icon className={cn("size-4", active && "text-sidebar-primary")} aria-hidden />
      <span className="flex-1">{n.label}</span>
      <CountBadge n={count} />
      {count ? <span className="sr-only"> (new)</span> : null}
    </Link>
  );
}

/** The grouped list of screens, used by the desktop rail and the phone "More" sheet. */
function NavGroups({ allowed, counts }: { allowed: string[]; counts: BadgeCounts }) {
  const isActive = useActive();
  return (
    <>
      {NAV_GROUPS.map((g) => {
        const items = NAV.filter((n) => n.group === g && allowed.includes(n.href) && !n.soon && !n.phoneOnly);
        if (!items.length) return null;
        return (
          <div key={g} className="mb-4">
            <p className="mb-1.5 px-3 text-[0.68rem] font-semibold tracking-[0.12em] text-muted-foreground uppercase">{g}</p>
            <ul className="space-y-0.5">
              {items.map((n) => (
                <li key={n.href}>
                  <NavLink n={n} active={isActive(n.href)} count={n.badge ? counts[n.badge] : undefined} />
                </li>
              ))}
            </ul>
          </div>
        );
      })}
    </>
  );
}

/** Desktop: grouped left rail, with the system-health card at the bottom. */
export function NavRail({ allowed, counts, footer }: { allowed: string[]; counts: BadgeCounts; footer?: React.ReactNode }) {
  return (
    <nav aria-label="Main" className="hidden w-60 shrink-0 border-r bg-sidebar md:block">
      <div className="sticky top-16 flex h-[calc(100dvh-4rem)] flex-col p-3 pt-5">
        <div className="min-h-0 flex-1 overflow-y-auto">
          <NavGroups allowed={allowed} counts={counts} />
        </div>
        {footer}
      </div>
    </nav>
  );
}

/** Phone: the main screens as tabs, everything else under "More". */
export function BottomNav({ allowed, counts, footer }: { allowed: string[]; counts: BadgeCounts; footer?: React.ReactNode }) {
  const isActive = useActive();
  const items = NAV.filter((n) => allowed.includes(n.href) && n.phone);
  // "/areas" is active on every area screen; the More tab lights up only for screens with no tab of their own
  const moreActive = NAV.some((n) => !n.phone && allowed.includes(n.href) && isActive(n.href) && !items.some((t) => isActive(t.href)));
  const tab = "relative flex h-14 w-full flex-col items-center justify-center gap-0.5 text-[0.7rem] text-muted-foreground";
  return (
    <nav aria-label="Main" className="fixed inset-x-0 bottom-0 z-40 border-t bg-surface/95 pb-[env(safe-area-inset-bottom)] backdrop-blur md:hidden">
      <ul className="grid" style={{ gridTemplateColumns: `repeat(${items.length + 1}, minmax(0, 1fr))` }}>
        {items.map((n) => {
          const active = isActive(n.href);
          const Icon = n.icon;
          const count = n.badge ? counts[n.badge] : undefined;
          return (
            <li key={n.href}>
              <Link href={n.href} aria-current={active ? "page" : undefined} className={cn(tab, active && "font-semibold text-primary")}>
                <Icon className="size-5" aria-hidden />
                {n.short}
                {count ? <span className="absolute top-2 left-1/2 ml-2 size-2 rounded-full bg-primary" aria-label={`${count} new`} /> : null}
              </Link>
            </li>
          );
        })}
        <li>
          <Sheet>
            <SheetTrigger className={cn(tab, moreActive && "font-semibold text-primary")}>
              <MoreHorizontal className="size-5" aria-hidden />
              More
            </SheetTrigger>
            <SheetContent side="left" className="w-72 p-3">
              <SheetTitle className="px-3 pt-2">Market Radar</SheetTitle>
              <div className="flex-1 overflow-y-auto">
                <NavGroups allowed={allowed} counts={counts} />
              </div>
              {footer}
            </SheetContent>
          </Sheet>
        </li>
      </ul>
    </nav>
  );
}
