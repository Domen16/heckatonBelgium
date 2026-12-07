"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { Loader2, Plus } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { useServerAction } from "@/hooks/use-server-action";
import type { Watch } from "@/lib/api/models";
import { createDigest, type DigestPeriod } from "./actions";

const PERIOD_LABEL: Record<DigestPeriod, string> = { daily: "Last 24 hours", weekly: "Last 7 days", all: "Everything" };

/** Pick a watch and a period, then the agent writes and verifies the digest. */
export function NewDigest({ watches }: { watches: Pick<Watch, "id" | "name" | "timing">[] }) {
  const router = useRouter();
  const [watchId, setWatchId] = useState(String(watches[0]?.id ?? ""));
  const [period, setPeriod] = useState<DigestPeriod>(watches[0]?.timing === "weekly" ? "weekly" : "daily");
  const [pending, run] = useServerAction();

  if (!watches.length) {
    return <p className="text-sm text-muted-foreground">Create a watch first: digests summarise what a watch found.</p>;
  }
  const watchLabel = watches.find((w) => String(w.id) === watchId)?.name ?? "Choose a watch";

  return (
    <form
      className="flex flex-col gap-3 sm:flex-row sm:items-end"
      onSubmit={(e) => {
        e.preventDefault();
        run(() => createDigest(Number(watchId), period), {
          success: () => "Digest written and verified",
          onSuccess: (d) => router.push(`/digests/${d.id}`),
        });
      }}
    >
      <div className="grid flex-1 gap-1.5">
        <Label htmlFor="watch">Watch</Label>
        <Select value={watchId} onValueChange={setWatchId}>
          <SelectTrigger id="watch" className="w-full">
            <SelectValue>{watchLabel}</SelectValue>
          </SelectTrigger>
          <SelectContent>
            {watches.map((w) => (
              <SelectItem key={w.id} value={String(w.id)}>
                {w.name}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </div>
      <div className="grid gap-1.5 sm:w-40">
        <Label htmlFor="period">Period</Label>
        <Select value={period} onValueChange={(v) => setPeriod(v as DigestPeriod)}>
          <SelectTrigger id="period" className="w-full">
            <SelectValue>{PERIOD_LABEL[period]}</SelectValue>
          </SelectTrigger>
          <SelectContent>
            {(Object.keys(PERIOD_LABEL) as DigestPeriod[]).map((p) => (
              <SelectItem key={p} value={p}>
                {PERIOD_LABEL[p]}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </div>
      <Button type="submit" disabled={pending || !watchId} className="sm:w-auto">
        {pending ? <Loader2 className="animate-spin" aria-hidden /> : <Plus aria-hidden />}
        {pending ? "Writing and verifying…" : "Write digest"}
      </Button>
    </form>
  );
}
