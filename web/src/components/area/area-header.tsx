import Link from "next/link";
import { Sparkles } from "lucide-react";
import { Button } from "@/components/ui/button";
import { askHref, type Area } from "@/lib/areas";
import { AREA_AGENTS } from "@/lib/domain/agent-flow";
import { MadeBy } from "@/components/agents/made-by";

/** The top of every area screen: what this area covers, which agents fill it, and a starter question for Ask. */
export function AreaHeader({ area, canAsk, ask, canOpenAgents = false }: { area: Area; canAsk: boolean; ask?: string; canOpenAgents?: boolean }) {
  const Icon = area.icon;
  return (
    <header className="mb-5 flex flex-col gap-3 sm:flex-row sm:items-start">
      <span className="grid size-11 shrink-0 place-items-center rounded-lg" style={{ background: `color-mix(in oklab, ${area.color} 16%, var(--card))` }}>
        <Icon className="size-5" style={{ color: area.color }} aria-hidden />
      </span>
      <div className="min-w-0 flex-1">
        <h1 className="font-heading text-2xl font-semibold tracking-tight">{area.label}</h1>
        <p className="mt-0.5 text-sm text-muted-foreground">{area.blurb}</p>
        <MadeBy agents={AREA_AGENTS[area.key]} linkable={canOpenAgents} className="mt-2" />
      </div>
      {canAsk && (
        <Button variant="outline" asChild className="shrink-0">
          <Link href={askHref(ask ?? area.ask)}>
            <Sparkles aria-hidden /> Ask about this
          </Link>
        </Button>
      )}
    </header>
  );
}
