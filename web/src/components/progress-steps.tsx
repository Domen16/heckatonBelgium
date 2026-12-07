"use client";

import { useEffect, useState } from "react";
import { CircleCheck, Loader2 } from "lucide-react";
import { cn } from "@/lib/utils";

/**
 * Shows what a slow server call is doing, step by step, while it runs. The steps advance on a
 * timer (the API does not stream progress), stopping at the last one until the result arrives.
 */
export function ProgressSteps({ steps, intervalMs = 2200 }: { steps: string[]; intervalMs?: number }) {
  const [step, setStep] = useState(0);
  useEffect(() => {
    const t = setInterval(() => setStep((s) => Math.min(s + 1, steps.length - 1)), intervalMs);
    return () => clearInterval(t);
  }, [steps.length, intervalMs]);
  return (
    <ol role="status" className="space-y-1 text-sm">
      {steps.map((s, i) => (
        <li
          key={s}
          className={cn("flex items-center gap-2", i > step ? "text-muted-foreground/50" : i < step ? "text-muted-foreground" : "")}
        >
          {i < step ? (
            <CircleCheck className="size-4 text-success" aria-hidden />
          ) : i === step ? (
            <Loader2 className="size-4 animate-spin text-primary" aria-hidden />
          ) : (
            <span className="size-4" aria-hidden />
          )}
          {s}
          {i === step ? "…" : ""}
        </li>
      ))}
    </ol>
  );
}
