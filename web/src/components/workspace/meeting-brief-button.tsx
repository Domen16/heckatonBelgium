"use client";

import { useState } from "react";
import ReactMarkdown from "react-markdown";
import { FileText, Loader2, Sparkles } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { ExternalLink } from "@/components/external-link";
import { useServerAction } from "@/hooks/use-server-action";
import { loadMeetingBrief, prepareMeetingBrief, type MeetingBrief } from "@/app/(app)/workspace/actions";

function BriefBody({ brief }: { brief: MeetingBrief }) {
  return (
    <article className="max-h-[60vh] overflow-y-auto text-sm [&_h1]:hidden [&_h2]:mt-3 [&_h2]:mb-1 [&_h2]:font-semibold [&_li]:ml-4 [&_li]:list-disc [&_p]:mb-2">
      <ReactMarkdown components={{ a: ({ href, children }) => <ExternalLink href={href}>{children}</ExternalLink> }}>{brief.markdown}</ReactMarkdown>
    </article>
  );
}

/** Prepare a pre-meeting briefing on one company. A model call (about $0.001), so only on click, never automatic. */
export function MeetingBriefButton({ companyId, company, defaultTopic }: { companyId: number; company: string; defaultTopic?: string }) {
  const [open, setOpen] = useState(false);
  const [topic, setTopic] = useState(defaultTopic ?? "");
  const [brief, setBrief] = useState<MeetingBrief | null>(null);
  const [pending, run] = useServerAction();
  return (
    <>
      <Button size="xs" variant="outline" onClick={() => setOpen(true)} aria-label={`Prepare a meeting briefing on ${company}`}>
        <FileText aria-hidden /> Brief
      </Button>
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent className="sm:max-w-2xl">
          <DialogHeader>
            <DialogTitle>Meeting briefing: {company}</DialogTitle>
            <DialogDescription>
              Written by the Companies agent from verified positions and documents; every line is sourced and checked. One model call
              (about $0.001), counted against the daily budget.
            </DialogDescription>
          </DialogHeader>
          {brief ? (
            <BriefBody brief={brief} />
          ) : (
            <form
              className="flex items-end gap-2"
              onSubmit={(e) => {
                e.preventDefault();
                run(() => prepareMeetingBrief(companyId, topic.trim() || null), { onSuccess: setBrief });
              }}
            >
              <div className="grid flex-1 gap-1.5">
                <Label htmlFor={`topic-${companyId}`}>Meeting topic (optional)</Label>
                <Input id={`topic-${companyId}`} value={topic} onChange={(e) => setTopic(e.target.value)} placeholder="e.g. aFRR, flexibility, network tariffs" />
              </div>
              <Button type="submit" disabled={pending}>
                {pending ? <Loader2 className="animate-spin" aria-hidden /> : <Sparkles aria-hidden />} Prepare
              </Button>
            </form>
          )}
        </DialogContent>
      </Dialog>
    </>
  );
}

/** Open one of my earlier briefings. */
export function OpenBriefButton({ id, label }: { id: number; label: string }) {
  const [brief, setBrief] = useState<MeetingBrief | null>(null);
  const [pending, run] = useServerAction();
  return (
    <>
      <button
        type="button"
        className="min-w-0 flex-1 truncate text-left hover:text-primary hover:underline disabled:opacity-60"
        disabled={pending}
        onClick={() => run(() => loadMeetingBrief(id), { onSuccess: setBrief })}
      >
        {label}
      </button>
      <Dialog open={!!brief} onOpenChange={(o) => !o && setBrief(null)}>
        <DialogContent className="sm:max-w-2xl">
          <DialogHeader>
            <DialogTitle>{brief ? `Meeting briefing: ${brief.company}` : "Meeting briefing"}</DialogTitle>
            <DialogDescription>{brief?.topic ? `Topic: ${brief.topic}` : "No topic given"}</DialogDescription>
          </DialogHeader>
          {brief && <BriefBody brief={brief} />}
        </DialogContent>
      </Dialog>
    </>
  );
}
