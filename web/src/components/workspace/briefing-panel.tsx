"use client";

import { useState } from "react";
import ReactMarkdown from "react-markdown";
import { Copy, Loader2, Newspaper } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { ExternalLink } from "@/components/external-link";
import { useServerAction } from "@/hooks/use-server-action";
import { generateBriefing } from "@/app/(app)/workspace/actions";
import type { Briefing, BriefingFrequency, BriefingTemplate } from "@/lib/api/persona-models";

const FREQ: Record<BriefingFrequency, string> = { shift: "every shift", daily: "daily", weekly: "weekly", off: "only when you ask" };

/** The persona's briefing templates as buttons; the result is shown here and can be copied as Markdown. */
export function BriefingPanel({ templates, frequency }: { templates: BriefingTemplate[]; frequency: BriefingFrequency }) {
  const [briefing, setBriefing] = useState<Briefing | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [pending, run] = useServerAction();
  const make = (key: string) => {
    setBusy(key);
    run(() => generateBriefing(key), { onSuccess: (b) => setBriefing(b) });
  };
  return (
    <div>
      <div className="flex flex-wrap items-center gap-2">
        {templates.map((t) => (
          <Button key={t.key} size="sm" variant={briefing?.template.key === t.key ? "default" : "outline"} disabled={pending} onClick={() => make(t.key)}>
            {pending && busy === t.key ? <Loader2 className="animate-spin" aria-hidden /> : <Newspaper aria-hidden />}
            {t.title} <span className="text-xs opacity-70">({t.hours} h)</span>
          </Button>
        ))}
        {briefing && (
          <Button
            size="sm"
            variant="ghost"
            className="ml-auto"
            onClick={() => navigator.clipboard.writeText(briefing.markdown).then(() => toast.success("Copied as Markdown"))}
          >
            <Copy aria-hidden /> Copy
          </Button>
        )}
      </div>
      <p className="mt-1.5 text-xs text-muted-foreground">
        Your preferred rhythm: {FREQ[frequency]}. Built from verified data by fixed rules: no model, no cost, nothing stored.
      </p>
      {briefing && (
        <article
          aria-live="polite"
          className="mt-3 max-h-[28rem] overflow-y-auto rounded-md border bg-surface p-3 text-sm [&_h1]:mb-1 [&_h1]:text-base [&_h1]:font-semibold [&_h2]:mt-3 [&_h2]:mb-1 [&_h2]:text-sm [&_h2]:font-semibold [&_li]:ml-4 [&_li]:list-disc [&_p]:mb-1.5 [&_em]:text-muted-foreground"
        >
          <ReactMarkdown components={{ a: ({ href, children }) => <ExternalLink href={href}>{children}</ExternalLink> }}>{briefing.markdown}</ReactMarkdown>
        </article>
      )}
    </div>
  );
}
