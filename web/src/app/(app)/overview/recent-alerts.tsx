import Link from "next/link";
import { ArrowRight, ChevronRight, TriangleAlert } from "lucide-react";
import type { AlertRow } from "@/lib/api/models";
import { alertTitle, fmtSpan, fmtValue } from "@/lib/domain/overview";
import { SeverityBadge } from "@/components/severity-badge";
import { cn } from "@/lib/utils";

export function RecentAlerts({ alerts, selected, alertHref }: { alerts: AlertRow[]; selected: number | null; alertHref: string }) {
  return (
    <section className="rounded-xl border bg-card shadow-xs">
      <div className="flex items-center gap-2 border-b px-4 py-3">
        <TriangleAlert className="size-4 text-primary" aria-hidden />
        <h2 className="font-semibold">Recent alerts</h2>
        <Link href="/feed" className="ml-auto flex items-center gap-1 text-sm font-medium text-brand-strong hover:underline">
          View feed <ArrowRight className="size-4" aria-hidden />
        </Link>
      </div>
      {alerts.length === 0 ? (
        <p className="px-4 py-6 text-sm text-muted-foreground">No alerts yet.</p>
      ) : (
        <ul className="divide-y">
          {alerts.map((a) => (
            <li key={a.id}>
              <Link
                href={alertHref.replace("{id}", String(a.id))}
                scroll={false}
                aria-current={a.id === selected ? "true" : undefined}
                className={cn("flex items-center gap-3 px-4 py-2.5 hover:bg-muted/60", a.id === selected && "bg-brand-soft hover:bg-brand-soft")}
              >
                <SeverityBadge severity={a.severity} className="w-[4.6rem] justify-center" />
                <span className="min-w-0 flex-1">
                  <span className="block truncate text-sm font-medium">{alertTitle(a)}</span>
                  <span className="block text-xs text-muted-foreground">{fmtSpan(a.happened_from, a.happened_to)}</span>
                </span>
                <span className="text-sm font-semibold whitespace-nowrap text-brand-strong tabular-nums">{fmtValue(a.new_value, a.unit)}</span>
                <ChevronRight className="size-4 shrink-0 text-muted-foreground" aria-hidden />
              </Link>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
