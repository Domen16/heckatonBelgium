import type { GraphEdge } from "@/lib/api/models";
import { chipFromEdge, markForEdge } from "@/lib/domain/evidence";
import { SourceChip } from "@/components/evidence/source-chip";
import { VerdictMark } from "@/components/evidence/verdict-mark";
import { predicateLabel } from "./kinds";

/** One verified line of the graph: who → does what → to what, its exact quote, source chip and verdict. */
export function FactLine({
  edge,
  name,
  onPick,
}: {
  edge: GraphEdge;
  name: (id: number) => string;
  onPick?: (id: number) => void;
}) {
  const ent = (id: number) =>
    onPick ? (
      <button type="button" onClick={() => onPick(id)} className="font-medium text-primary hover:underline">
        {name(id)}
      </button>
    ) : (
      <span className="font-medium">{name(id)}</span>
    );
  return (
    <div className="text-sm">
      <p className="leading-snug">
        {ent(edge.source)} <span className="rounded bg-muted px-1 text-xs">{predicateLabel(edge.predicate)}</span> {ent(edge.target)}
        {edge.detail && <span className="text-muted-foreground"> ({edge.detail})</span>}
      </p>
      {edge.quote && (
        <blockquote className="mt-1 border-l-2 border-primary/40 pl-2 text-xs text-foreground/80 italic">&ldquo;{edge.quote}&rdquo;</blockquote>
      )}
      <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
        <SourceChip chip={chipFromEdge(edge)} />
        <VerdictMark detail={markForEdge(edge)} />
      </div>
    </div>
  );
}
