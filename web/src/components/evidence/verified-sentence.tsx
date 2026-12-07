import { cn } from "@/lib/utils";
import { chipFromCitation, markForRemoved, markForSentence, stripCitations } from "@/lib/domain/evidence";
import type { RemovedSentence, Sentence } from "@/lib/api/models";
import { SourceChip } from "./source-chip";
import { VerdictMark } from "./verdict-mark";

/**
 * One sentence with its evidence: the text, a chip per source (publisher · date · link) and
 * the verdict mark (✓ verified, ◐ partly, ⚠ not verified, ✗ removed) with the reason on hover.
 *
 *   <VerifiedSentence sentence={s} />            a kept sentence from /ask or a digest
 *   <VerifiedSentence removed={r} />             a sentence the checks took out (audit trail)
 */
export function VerifiedSentence({
  sentence,
  removed,
  className,
}: {
  sentence?: Sentence;
  removed?: RemovedSentence;
  className?: string;
}) {
  if (removed) {
    return (
      <p className={cn("leading-relaxed text-muted-foreground", className)}>
        <span className="line-through decoration-danger/60">{stripCitations(removed.text)}</span>{" "}
        <VerdictMark detail={markForRemoved(removed)} />
      </p>
    );
  }
  if (!sentence) return null;
  const mark = markForSentence(sentence);
  return (
    <p className={cn("leading-relaxed", className)}>
      <span>{stripCitations(sentence.text)}</span>
      {sentence.citations.map((c) => (
        <span key={`${c.type}:${c.id}`}>
          {" "}
          <SourceChip chip={chipFromCitation(c)} />
        </span>
      ))}
      {mark && (
        <>
          {" "}
          <VerdictMark detail={mark} />
        </>
      )}
    </p>
  );
}
