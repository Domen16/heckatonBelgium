import type { Digest } from "@/lib/api/models";
import { digestCitations } from "@/lib/domain/digest";
import { chipFromCitation } from "@/lib/domain/evidence";
import { Panel } from "@/components/panel";
import { SourceChip } from "@/components/evidence/source-chip";

/** Every source the digest cites, once. */
export function DigestSources({ d }: { d: Digest }) {
  const citations = digestCitations(d);
  if (!citations.length) return null;
  return (
    <Panel title="Sources">
      <ul className="space-y-1.5">
        {citations.map((c) => (
          <li key={`${c.type}:${c.id}`} className="flex flex-wrap items-center gap-2 text-sm">
            <SourceChip chip={chipFromCitation(c)} />
            <span className="min-w-0 text-xs text-muted-foreground">{c.label}</span>
          </li>
        ))}
      </ul>
    </Panel>
  );
}
