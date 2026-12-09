"use client";

import { useState, useTransition } from "react";
import { useRouter } from "next/navigation";
import { toast } from "sonner";
import { ArrowDown, ArrowUp, Loader2, Plus, Save, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { Switch } from "@/components/ui/switch";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Panel } from "@/components/panel";
import { ErrorPanel } from "@/components/error-panel";
import { RadioChoice } from "@/components/form/fields";
import type { Newsletter, NewsletterSection } from "@/lib/api/models";
import { createNewsletter, updateNewsletter } from "./actions";

/** Ready-made prompts: a click adds one as a section. */
const EXAMPLES: { title: string; prompt: string }[] = [
  { title: "Prices", prompt: "Tell me about the highest and lowest imbalance and day-ahead prices in Belgium" },
  { title: "Regulation", prompt: "Notify me about new CREG and ACER decisions, publications and consultations" },
  { title: "Outages", prompt: "Tell me about forced outages of Belgian power plants" },
  { title: "Tenders", prompt: "Notify me about grid tenders that open, close or are awarded" },
  { title: "Storage and hydrogen", prompt: "Keep me posted on battery storage and hydrogen projects" },
  { title: "Competitors", prompt: "What did other TSOs and market parties announce or decide?" },
];

const WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];

type Form = Omit<Newsletter, "id" | "owner" | "sections"> & { sections: NewsletterSection[] };

function blank(): Form {
  return {
    title: "",
    intro: "",
    cadence: "weekly",
    send_hour: 7,
    weekday: 1,
    channel: "email",
    email: "",
    active: true,
    sections: [{ title: "", prompt: "" }],
  };
}

/** Build a newsletter: a title, when to send it, and one section per prompt ("notify me about ..."). */
export function NewsletterForm({ newsletter }: { newsletter?: Newsletter }) {
  const router = useRouter();
  const [f, setF] = useState<Form>(() =>
    newsletter
      ? { ...newsletter, intro: newsletter.intro ?? "", email: newsletter.email ?? "", sections: newsletter.sections }
      : blank(),
  );
  const [error, setError] = useState<string | null>(null);
  const [pending, start] = useTransition();
  const patch = (p: Partial<Form>) => setF((s) => ({ ...s, ...p }));
  const setSection = (i: number, p: Partial<NewsletterSection>) =>
    setF((s) => ({ ...s, sections: s.sections.map((x, j) => (j === i ? { ...x, ...p } : x)) }));
  const move = (i: number, d: -1 | 1) =>
    setF((s) => {
      const a = [...s.sections];
      [a[i], a[i + d]] = [a[i + d], a[i]];
      return { ...s, sections: a };
    });
  const remove = (i: number) => setF((s) => ({ ...s, sections: s.sections.filter((_, j) => j !== i) }));
  const add = (sec: NewsletterSection = { title: "", prompt: "" }) =>
    setF((s) => {
      // an empty first section is replaced, not kept above the example
      const kept = s.sections.filter((x) => x.prompt.trim() || x.title?.trim());
      return { ...s, sections: [...kept, sec].slice(0, 12) };
    });

  const filled = f.sections.filter((s) => s.prompt.trim().length >= 3);
  const canSave = f.title.trim() && filled.length > 0 && !pending;

  function submit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    const body = {
      title: f.title.trim(),
      intro: f.intro?.trim() || null,
      cadence: f.cadence,
      send_hour: Number(f.send_hour),
      weekday: Number(f.weekday),
      channel: f.channel,
      email: f.email?.trim() || null,
      active: f.active,
      sections: filled.map((s) => ({ title: s.title?.trim() || null, prompt: s.prompt.trim() })),
    };
    start(async () => {
      const r = newsletter ? await updateNewsletter(newsletter.id, body) : await createNewsletter(body);
      if (!r.ok) return setError(r.message);
      toast.success(newsletter ? "Newsletter saved" : "Newsletter created");
      router.push(`/newsletters/${r.data.id}`);
    });
  }

  return (
    <form onSubmit={submit} className="space-y-5">
      <Panel title="Name and introduction">
        <div className="grid gap-3">
          <Input
            value={f.title}
            onChange={(e) => patch({ title: e.target.value })}
            required
            maxLength={120}
            placeholder="e.g. My Monday market letter"
            aria-label="Newsletter title"
          />
          <Textarea
            value={f.intro ?? ""}
            onChange={(e) => patch({ intro: e.target.value })}
            maxLength={600}
            rows={2}
            placeholder="Optional: a line at the top of every issue"
            aria-label="Introduction"
          />
        </div>
      </Panel>

      <Panel
        title="Sections"
        hint="Each section is a prompt: say what you want to hear about. For every issue the agent answers it from the knowledge base (approved sources only, every sentence cited and checked) and adds the matching alerts of the period."
      >
        <ol className="space-y-3">
          {f.sections.map((s, i) => (
            <li key={i} className="rounded-md border bg-surface p-3">
              <div className="mb-2 flex items-center gap-2">
                <span className="text-xs font-semibold text-muted-foreground">Section {i + 1}</span>
                <Input
                  value={s.title ?? ""}
                  onChange={(e) => setSection(i, { title: e.target.value })}
                  maxLength={120}
                  placeholder="Heading (optional: taken from the prompt)"
                  aria-label={`Section ${i + 1} heading`}
                  className="h-8 flex-1"
                />
                <Button type="button" variant="ghost" size="icon" disabled={i === 0} onClick={() => move(i, -1)} aria-label="Move up">
                  <ArrowUp aria-hidden />
                </Button>
                <Button
                  type="button"
                  variant="ghost"
                  size="icon"
                  disabled={i === f.sections.length - 1}
                  onClick={() => move(i, 1)}
                  aria-label="Move down"
                >
                  <ArrowDown aria-hidden />
                </Button>
                <Button
                  type="button"
                  variant="ghost"
                  size="icon"
                  disabled={f.sections.length === 1}
                  onClick={() => remove(i)}
                  aria-label="Remove section"
                >
                  <Trash2 aria-hidden />
                </Button>
              </div>
              <Textarea
                value={s.prompt}
                onChange={(e) => setSection(i, { prompt: e.target.value })}
                maxLength={600}
                rows={2}
                placeholder="Notify me about …"
                aria-label={`Section ${i + 1} prompt`}
              />
            </li>
          ))}
        </ol>
        <div className="mt-3 flex flex-wrap items-center gap-2">
          <Button type="button" variant="outline" size="sm" onClick={() => add()} disabled={f.sections.length >= 12}>
            <Plus aria-hidden /> Add section
          </Button>
          <span className="text-xs text-muted-foreground">or start from:</span>
          {EXAMPLES.map((ex) => (
            <Button
              key={ex.title}
              type="button"
              variant="secondary"
              size="sm"
              onClick={() => add({ ...ex })}
              disabled={f.sections.length >= 12}
            >
              {ex.title}
            </Button>
          ))}
        </div>
      </Panel>

      <Panel title="When and where">
        <div className="grid gap-5 sm:grid-cols-3">
          <RadioChoice
            label="How often"
            value={f.cadence}
            onChange={(cadence) => patch({ cadence })}
            options={[
              ["daily", "Every day"],
              ["weekly", "Every week"],
              ["manual", "Only when I press Send"],
            ]}
          />
          <div className="grid content-start gap-3">
            {f.cadence !== "manual" && (
              <>
                {f.cadence === "weekly" && (
                  <div className="grid gap-1.5">
                    <Label htmlFor="weekday">Day</Label>
                    <Select value={String(f.weekday)} onValueChange={(v) => patch({ weekday: Number(v) })}>
                      <SelectTrigger id="weekday" className="w-full">
                        <SelectValue>{WEEKDAYS[f.weekday - 1]}</SelectValue>
                      </SelectTrigger>
                      <SelectContent>
                        {WEEKDAYS.map((d, i) => (
                          <SelectItem key={d} value={String(i + 1)}>
                            {d}
                          </SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                  </div>
                )}
                <div className="grid gap-1.5">
                  <Label htmlFor="hour">Time (Brussels)</Label>
                  <Select value={String(f.send_hour)} onValueChange={(v) => patch({ send_hour: Number(v) })}>
                    <SelectTrigger id="hour" className="w-full">
                      <SelectValue>{`${String(f.send_hour).padStart(2, "0")}:00`}</SelectValue>
                    </SelectTrigger>
                    <SelectContent>
                      {Array.from({ length: 24 }, (_, h) => (
                        <SelectItem key={h} value={String(h)}>
                          {`${String(h).padStart(2, "0")}:00`}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                </div>
              </>
            )}
            <label className="flex items-center gap-2 text-sm">
              <Switch checked={f.active} onCheckedChange={(active) => patch({ active })} /> Active
            </label>
          </div>
          <div className="grid content-start gap-3">
            <RadioChoice
              label="Send by"
              value={f.channel}
              onChange={(channel) => patch({ channel })}
              options={[
                ["email", "Email"],
                ["teams", "Teams"],
                ["log", "Only keep it in the app"],
              ]}
            />
            {f.channel === "email" && (
              <div className="grid gap-1.5">
                <Label htmlFor="email">Email address</Label>
                <Input
                  id="email"
                  type="email"
                  value={f.email ?? ""}
                  onChange={(e) => patch({ email: e.target.value })}
                  maxLength={200}
                  placeholder="empty: the address in your settings"
                />
              </div>
            )}
          </div>
        </div>
      </Panel>

      {error && <ErrorPanel title="Not saved" message={error} />}

      <div className="sticky bottom-16 z-10 -mx-4 flex justify-end gap-2 border-t bg-background/95 px-4 py-3 backdrop-blur md:bottom-0">
        <Button type="button" variant="outline" onClick={() => router.back()}>
          Cancel
        </Button>
        <Button type="submit" disabled={!canSave}>
          {pending ? <Loader2 className="animate-spin" aria-hidden /> : <Save aria-hidden />}
          {newsletter ? "Save changes" : "Create newsletter"}
        </Button>
      </div>
    </form>
  );
}
