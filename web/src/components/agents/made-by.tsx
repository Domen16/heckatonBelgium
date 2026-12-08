import Link from "next/link";
import type { AgentKey } from "@/lib/api/models";
import { AGENT_INFO } from "@/lib/domain/agents";
import { AGENT_ICON } from "@/components/agents/agent-icon";
import { cn } from "@/lib/utils";

/**
 * "Made by" a row of agent chips, so every screen says which agents produced what is on it.
 * Agent pages are for administrators, so a chip links there only when `linkable` (the caller checks
 * the manage_users permission); for everyone else it is a label with the agent's job as its tooltip.
 */
export function MadeBy({
  agents,
  linkable,
  label = "Made by",
  className,
}: {
  agents: AgentKey[];
  linkable: boolean;
  label?: string;
  className?: string;
}) {
  if (!agents.length) return null;
  return (
    <span className={cn("flex flex-wrap items-center gap-1.5 text-xs text-muted-foreground", className)}>
      <span>{label}</span>
      {agents.map((k) => {
        const Icon = AGENT_ICON[k];
        const chip = (
          <>
            <Icon className="size-3.5 text-brand-strong" aria-hidden />
            {AGENT_INFO[k].name}
          </>
        );
        const cls = "inline-flex items-center gap-1 rounded-full border bg-surface px-2 py-0.5 font-medium text-foreground";
        return linkable ? (
          <Link key={k} href={`/agents/${k}`} title={AGENT_INFO[k].does} className={cn(cls, "hover:border-primary hover:text-primary")}>
            {chip}
          </Link>
        ) : (
          <span key={k} title={AGENT_INFO[k].does} className={cls}>
            {chip}
          </span>
        );
      })}
    </span>
  );
}
