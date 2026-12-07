"use client";

import { useState, useTransition } from "react";
import { useRouter } from "next/navigation";
import { toast } from "sonner";
import { Loader2, Save } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Panel } from "@/components/panel";
import { ErrorPanel } from "@/components/error-panel";
import type { ChangeRule, Watch, WatchTemplate } from "@/lib/api/models";
import { formFromTemplate, formFromWatch, toWatchBody, type WatchFormState } from "@/lib/domain/watch";
import { createWatch, updateWatch } from "./actions";
import { DeliveryFields, ThresholdFields } from "./delivery-fields";
import { ScopeFields } from "./scope-fields";
import { TemplatePicker } from "./template-picker";

function savedMessage(isEdit: boolean, delivered: number) {
  const head = isEdit ? "Watch saved" : "Watch created";
  return delivered ? `${head}: ${delivered} matching alert${delivered === 1 ? "" : "s"} added to your feed` : head;
}

/** Create a watch (from a template or blank) or edit one. Holds the form state and saves it. */
export function WatchForm({
  templates,
  rules,
  publishers,
  watch,
}: {
  templates: WatchTemplate[];
  rules: ChangeRule[];
  publishers: string[];
  watch?: Watch;
}) {
  const router = useRouter();
  const [f, setF] = useState<WatchFormState>(() => (watch ? formFromWatch(watch) : formFromTemplate(templates[0] ?? null)));
  const [error, setError] = useState<string | null>(null);
  const [pending, start] = useTransition();
  const patch = (p: Partial<WatchFormState>) => setF((s) => ({ ...s, ...p }));

  function submit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    const body = toWatchBody(f);
    start(async () => {
      const r = watch ? await updateWatch(watch.id, body) : await createWatch({ ...body, template: f.template });
      if (!r.ok) return setError(r.message);
      toast.success(savedMessage(!!watch, r.data.delivered));
      router.push("/watches");
    });
  }

  return (
    <form onSubmit={submit} className="space-y-5">
      {!watch && templates.length > 0 && (
        <Panel title="Start from" hint="A template fills in sensible defaults for a role. You can change everything below.">
          <TemplatePicker templates={templates} selected={f.template} onPick={(t) => setF((s) => formFromTemplate(t, s.name))} />
        </Panel>
      )}

      <Panel title="Name">
        <Input
          id="name"
          value={f.name}
          onChange={(e) => patch({ name: e.target.value })}
          required
          maxLength={120}
          placeholder="e.g. My aFRR watch"
          aria-label="Watch name"
        />
      </Panel>

      <Panel title="What to watch" hint="Leave a group empty to include everything in it.">
        <ScopeFields value={f} onChange={patch} rules={rules} publishers={publishers} />
      </Panel>

      <Panel title="My thresholds" hint="Personal limits on top of the shared rules. Leave empty to use the rule's own threshold.">
        <ThresholdFields value={f.overrides} onChange={(overrides) => patch({ overrides })} />
      </Panel>

      <Panel title="How to tell me">
        <DeliveryFields value={f} onChange={patch} />
      </Panel>

      {error && <ErrorPanel title="Not saved" message={error} />}

      <div className="sticky bottom-16 z-10 -mx-4 flex justify-end gap-2 border-t bg-background/95 px-4 py-3 backdrop-blur md:bottom-0">
        <Button type="button" variant="outline" onClick={() => router.push("/watches")}>
          Cancel
        </Button>
        <Button type="submit" disabled={pending || !f.name.trim()}>
          {pending ? <Loader2 className="animate-spin" aria-hidden /> : <Save aria-hidden />}
          {watch ? "Save changes" : "Create watch"}
        </Button>
      </div>
    </form>
  );
}
