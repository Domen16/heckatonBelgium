"use client";

import { useState, useTransition } from "react";
import { useRouter } from "next/navigation";
import { toast } from "sonner";
import { FlaskConical, Loader2, Send } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import type { OnboardResult } from "@/lib/api/models";
import { ErrorPanel } from "@/components/error-panel";
import { onboardSource } from "../actions";
import { OnboardLog } from "./onboard-log";

/**
 * URL + publisher in, then a dry run. "Propose" unlocks only after a successful dry run for exactly
 * the inputs on screen; the agent can only ever create a *proposed* source.
 */
export function OnboardForm() {
  const router = useRouter();
  const [url, setUrl] = useState("");
  const [publisher, setPublisher] = useState("");
  const [name, setName] = useState("");
  const [exempt, setExempt] = useState("");
  const [result, setResult] = useState<OnboardResult | null>(null);
  const [checked, setChecked] = useState<string | null>(null); // the inputs the dry run was for
  const [error, setError] = useState<string | null>(null);
  const [pending, start] = useTransition();
  const key = JSON.stringify([url, publisher, name, exempt]);

  function run(dry: boolean) {
    setError(null);
    start(async () => {
      const r = await onboardSource({ url, publisher, name, dry_run: dry, robots_exempt_reason: exempt });
      if (!r.ok) {
        setError(r.message);
        return;
      }
      setResult(r.data);
      if (dry) setChecked(r.data.ok ? key : null);
      else if (r.data.ok) {
        toast.success("Proposed source created. An approver must now approve it.");
        router.push("/sources?status=proposed");
      }
    });
  }

  return (
    <div className="space-y-4">
      <form
        className="space-y-4 rounded-lg border bg-card p-4 shadow-xs"
        onSubmit={(e) => {
          e.preventDefault();
          run(true);
        }}
      >
        <div className="grid gap-1.5">
          <Label htmlFor="url">Feed or API address</Label>
          <Input id="url" type="url" required value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://energy.ec.europa.eu/node/2/rss_en" />
          <p className="text-xs text-muted-foreground">RSS/Atom feeds and JSON APIs work in v1. Plain web pages come later.</p>
        </div>
        <div className="grid gap-4 sm:grid-cols-2">
          <div className="grid gap-1.5">
            <Label htmlFor="publisher">Publisher</Label>
            <Input id="publisher" required value={publisher} onChange={(e) => setPublisher(e.target.value)} placeholder="European Commission" />
          </div>
          <div className="grid gap-1.5">
            <Label htmlFor="sname">Name (optional)</Label>
            <Input id="sname" value={name} onChange={(e) => setName(e.target.value)} placeholder="Taken from the feed if empty" />
          </div>
        </div>
        <details>
          <summary className="cursor-pointer text-sm text-muted-foreground">robots.txt says no, but this is an official public API?</summary>
          <div className="mt-2 grid gap-1.5">
            <Label htmlFor="exempt">Exemption reason</Label>
            <Textarea id="exempt" rows={2} value={exempt} onChange={(e) => setExempt(e.target.value)} placeholder="e.g. official documented public API under an open data licence" />
            <p className="text-xs text-muted-foreground">Written into the draft config, so the approver sees it.</p>
          </div>
        </details>
        <div className="flex flex-wrap gap-2">
          <Button type="submit" variant="outline" disabled={pending}>
            {pending ? <Loader2 className="animate-spin" aria-hidden /> : <FlaskConical aria-hidden />}
            Check (dry run)
          </Button>
          <Button type="button" disabled={pending || checked !== key} onClick={() => run(false)} title={checked !== key ? "Run a successful check first" : undefined}>
            <Send aria-hidden /> Propose this source
          </Button>
        </div>
      </form>

      {error && <ErrorPanel title="Check failed" message={error} />}

      {pending && (
        <p role="status" className="flex items-center gap-2 text-sm text-muted-foreground">
          <Loader2 className="size-4 animate-spin" aria-hidden /> Fetching robots.txt, the terms and two sample items. This can take a few seconds.
        </p>
      )}

      {result && !pending && <OnboardLog result={result} />}
    </div>
  );
}
