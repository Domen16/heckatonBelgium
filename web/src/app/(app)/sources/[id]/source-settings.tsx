import { Settings2 } from "lucide-react";
import type { SourceDetail } from "@/lib/api/models";
import { Panel } from "@/components/panel";
import { DefinitionList } from "@/components/definition-list";
import { fmtDateTime } from "@/lib/format";

export function SourceSettings({ source: s }: { source: SourceDetail }) {
  return (
    <Panel title="Settings" icon={Settings2} hint="Changing any of these on an approved source sends it back to proposed.">
      <DefinitionList
        className="gap-x-3"
        items={[
          ["Schedule", s.schedule],
          ["Domains", s.allowed_domains.join(", ")],
          ["Max items", String(s.max_items ?? "–")],
          ["Min interval", s.min_interval_s != null ? `${s.min_interval_s} s` : "–"],
          ["Owner", s.owner ?? "–"],
          ["Created", fmtDateTime(s.created_at)],
        ]}
      />
      {s.legal_notes && <p className="mt-3 rounded bg-muted px-2 py-1.5 text-xs">{s.legal_notes}</p>}
      <details className="mt-3">
        <summary className="cursor-pointer text-xs font-medium text-muted-foreground">Collector config (JSON)</summary>
        <pre className="mt-1 overflow-x-auto rounded bg-muted p-2 text-xs">{JSON.stringify(s.config, null, 2)}</pre>
      </details>
    </Panel>
  );
}
