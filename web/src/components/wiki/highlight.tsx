import { splitHighlights } from "@/lib/wiki-links";
import { cn } from "@/lib/utils";

/** A search snippet with the matching words marked. */
export function Highlight({ text, className }: { text: string | null | undefined; className?: string }) {
  const parts = splitHighlights(text);
  if (!parts.length) return null;
  return (
    <span className={className}>
      {parts.map((p, i) =>
        p.hit ? (
          <mark key={i} className={cn("rounded-sm bg-brand-soft px-0.5 font-medium text-brand-strong")}>
            {p.text}
          </mark>
        ) : (
          <span key={i}>{p.text}</span>
        ),
      )}
    </span>
  );
}
