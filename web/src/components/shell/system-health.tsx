import Link from "next/link";
import type { Shell } from "@/lib/api/models";
import { cn } from "@/lib/utils";

/** Sidebar footer: are the agents well? Admins can open the AI Agents page from it. */
export function SystemHealth({ health, href }: { health: Shell["health"]; href?: string }) {
  const ok = health.state === "healthy";
  const body = (
    <>
      <span className={cn("size-2.5 shrink-0 rounded-full", ok ? "bg-success" : "bg-danger")} aria-hidden />
      <span className="min-w-0 flex-1 leading-tight">
        <span className="block text-sm font-semibold">{ok ? "System healthy" : "Agents need attention"}</span>
        <span className="block text-xs text-muted-foreground">
          {health.active_agents}/{health.agents} agents active (24 h)
        </span>
      </span>
      <span className="flex h-6 items-end gap-0.5" aria-hidden>
        {[0.45, 0.7, 1].map((h) => (
          <span key={h} className="w-1 rounded-sm bg-primary" style={{ height: `${h * 100}%` }} />
        ))}
      </span>
    </>
  );
  const cls = "mt-3 flex items-center gap-2.5 rounded-lg border bg-card px-3 py-2.5 shadow-xs";
  return href ? (
    <Link href={href} className={cn(cls, "hover:bg-muted focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none")}>
      {body}
    </Link>
  ) : (
    <div className={cls}>{body}</div>
  );
}
