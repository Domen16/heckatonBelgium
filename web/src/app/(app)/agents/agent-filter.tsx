"use client";

import { useRouter } from "next/navigation";
import type { AgentKey } from "@/lib/api/models";
import { AGENT_INFO } from "@/lib/domain/agents";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";

const ALL = "all";

/** Pick one agent for the activity log; the choice lives in the URL. */
export function AgentFilter({ value, hrefs, allHref, counts }: { value?: AgentKey; hrefs: Record<AgentKey, string>; allHref: string; counts: Record<AgentKey, number> }) {
  const router = useRouter();
  return (
    <Select
      value={value ?? ALL}
      onValueChange={(v) => router.push(v === ALL ? allHref : hrefs[v as AgentKey], { scroll: false })}
    >
      <SelectTrigger className="w-56" aria-label="Agent">
        <SelectValue />
      </SelectTrigger>
      <SelectContent>
        <SelectItem value={ALL}>All agents</SelectItem>
        {(Object.keys(hrefs) as AgentKey[]).map((k) => (
          <SelectItem key={k} value={k}>
            {AGENT_INFO[k].name} <span className="text-muted-foreground tabular-nums">{counts[k]}</span>
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  );
}
