"use client";

import { Sparkles } from "lucide-react";
import type { WatchTemplate } from "@/lib/api/models";
import { cn } from "@/lib/utils";

/** Role templates as cards, plus "Blank watch". `selected` is the template key, null for blank. */
export function TemplatePicker({
  templates,
  selected,
  onPick,
}: {
  templates: WatchTemplate[];
  selected: string | null;
  onPick: (t: WatchTemplate | null) => void;
}) {
  return (
    <div className="grid gap-2 sm:grid-cols-2">
      {[...templates, null].map((t) => {
        const active = selected === (t?.key ?? null);
        return (
          <button
            key={t?.key ?? "blank"}
            type="button"
            onClick={() => onPick(t)}
            aria-pressed={active}
            className={cn(
              "rounded-lg border p-3 text-left transition-colors hover:border-primary/50",
              active ? "border-primary bg-accent ring-1 ring-primary" : "bg-surface",
            )}
          >
            <span className="flex items-center gap-1.5 text-sm font-medium">
              {t && <Sparkles className="size-3.5 text-primary" aria-hidden />}
              {t?.name ?? "Blank watch"}
            </span>
            <span className="mt-0.5 block text-xs text-muted-foreground">{t?.description ?? "Start empty and pick everything yourself."}</span>
          </button>
        );
      })}
    </div>
  );
}
