"use client";

import { useState } from "react";
import { Check, X, Contrast, TriangleAlert } from "lucide-react";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { cn } from "@/lib/utils";
import type { MarkDetail, MarkKind } from "@/lib/domain/evidence";


const STYLE: Record<MarkKind, { icon: typeof Check; label: string; cls: string }> = {
  supported: { icon: Check, label: "Verified", cls: "bg-success-soft text-success border-success/30" },
  partly: { icon: Contrast, label: "Partly supported", cls: "bg-warning-soft text-warning border-warning/30" },
  not_supported: { icon: X, label: "Not supported", cls: "bg-danger-soft text-danger border-danger/30" },
  unverified: { icon: TriangleAlert, label: "Not verified", cls: "bg-warning-soft text-warning border-warning/30" },
  removed: { icon: X, label: "Removed by the checks", cls: "bg-danger-soft text-danger border-danger/30" },
};


/**
 * Verified / partly / not verified / removed, with the reason. Opens on hover (desktop) and on tap or keyboard (phone, a11y).
 */
export function VerdictMark({ detail, className }: { detail: MarkDetail; className?: string }) {
  const [open, setOpen] = useState(false);
  const s = STYLE[detail.kind];
  const Icon = s.icon;
  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>
        <button
          type="button"
          aria-label={`${s.label}${detail.reason ? `: ${detail.reason}` : ""}`}
          onMouseEnter={() => setOpen(true)}
          onMouseLeave={() => setOpen(false)}
          className={cn(
            "inline-flex size-5 shrink-0 items-center justify-center rounded-full border align-middle transition-transform hover:scale-110 focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none",
            s.cls,
            className,
          )}
        >
          <Icon className="size-3" strokeWidth={3} aria-hidden />
        </button>
      </PopoverTrigger>
      <PopoverContent
        side="top"
        align="start"
        className="w-72 p-3 text-xs"
        onMouseEnter={() => setOpen(true)}
        onMouseLeave={() => setOpen(false)}
        onOpenAutoFocus={(e) => e.preventDefault()}
      >
        <div className="flex items-center gap-2">
          <span className={cn("inline-flex size-5 items-center justify-center rounded-full border", s.cls)}>
            <Icon className="size-3" strokeWidth={3} aria-hidden />
          </span>
          <span className="text-sm font-semibold">{s.label}</span>
        </div>
        {detail.reason && <p className="mt-2 leading-relaxed text-foreground/90">{detail.reason}</p>}
        <dl className="mt-2 space-y-0.5 text-muted-foreground">
          {detail.codeCheck && (
            <div>
              <dt className="inline font-medium">Citation check: </dt>
              <dd className="inline">{detail.codeCheck}</dd>
            </div>
          )}
          {detail.checkedBy && (
            <div>
              <dt className="inline font-medium">Meaning checked by: </dt>
              <dd className="inline">{detail.checkedBy}</dd>
            </div>
          )}
        </dl>
      </PopoverContent>
    </Popover>
  );
}
