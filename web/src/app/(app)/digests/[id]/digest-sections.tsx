import { Lightbulb, Newspaper, Telescope } from "lucide-react";
import type { Digest } from "@/lib/api/models";
import { digestSections } from "@/lib/domain/digest";
import { Panel } from "@/components/panel";
import { VerifiedSentence } from "@/components/evidence/verified-sentence";

const SECTION_ICON: Record<string, typeof Newspaper> = {
  Headlines: Newspaper,
  "Why this matters for you": Lightbulb,
  "Watch next": Telescope,
};

/** The digest's checked sentences, grouped under the headings the model wrote. */
export function DigestSections({ d }: { d: Digest }) {
  return (
    <div className="space-y-4">
      {digestSections(d).map((sec) => (
        <Panel key={sec.title} title={sec.title} icon={SECTION_ICON[sec.title] ?? Newspaper} className="sm:p-5">
          <ul className="space-y-2.5">
            {sec.sentences.map((s, i) => (
              <li key={i} className="flex gap-2.5">
                <span aria-hidden className="mt-2.5 size-1.5 shrink-0 rounded-full bg-muted-foreground/50" />
                <VerifiedSentence sentence={s} className="text-[0.95rem]" />
              </li>
            ))}
          </ul>
        </Panel>
      ))}
    </div>
  );
}
