"use client";

import { useRef, useTransition } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { CalendarDays, RefreshCw } from "lucide-react";
import type { OverviewRange } from "@/lib/api/models";
import { cn } from "@/lib/utils";

const RANGES: OverviewRange[] = ["24h", "7d", "30d", "90d"];

/** Range pills, a day picker and the data's freshness; all of it lives in the URL. */
export function OverviewToolbar({
  range,
  day,
  hrefs,
  dayHref,
  asOfLabel,
  fresh,
  minDay,
  maxDay,
}: {
  range: OverviewRange;
  day: string | null;
  hrefs: Record<OverviewRange, string>;
  /** the URL for a picked day, with {day} as placeholder */
  dayHref: string;
  asOfLabel: string | null;
  fresh: boolean;
  minDay?: string;
  maxDay?: string;
}) {
  const router = useRouter();
  const input = useRef<HTMLInputElement>(null);
  const [pending, start] = useTransition();
  return (
    <div className="flex flex-wrap items-center gap-2">
      <div role="tablist" aria-label="Time range" className="flex rounded-lg border bg-surface p-0.5">
        {RANGES.map((r) => (
          <Link
            key={r}
            href={hrefs[r]}
            role="tab"
            aria-selected={r === range}
            scroll={false}
            className={cn(
              "rounded-md px-3 py-1 text-sm transition-colors",
              r === range ? "bg-primary font-semibold text-primary-foreground" : "text-foreground hover:bg-muted",
            )}
          >
            {r}
          </Link>
        ))}
      </div>
      <label
        className={cn(
          "relative flex h-8 cursor-pointer items-center gap-1.5 rounded-lg border bg-surface px-2.5 text-sm hover:bg-muted focus-within:ring-2 focus-within:ring-ring",
          day && "border-primary text-brand-strong",
        )}
        title="Show the 24 hours of one day"
        onClick={() => input.current?.showPicker?.()}
      >
        <CalendarDays className="size-4" aria-hidden />
        <span className={cn(!day && "sr-only")}>{day ? new Date(day).toLocaleDateString("en-GB", { day: "2-digit", month: "short", timeZone: "UTC" }) : "Pick a day"}</span>
        <input
          ref={input}
          type="date"
          value={day ?? ""}
          min={minDay}
          max={maxDay}
          onChange={(e) => e.target.value && router.push(dayHref.replace("{day}", e.target.value), { scroll: false })}
          className="absolute inset-0 -z-10 opacity-0"
          aria-label="Day"
        />
      </label>
      <div className="flex h-8 items-center rounded-lg border bg-surface text-sm">
        <span className="flex items-center gap-1.5 px-2.5" title={fresh ? "New Elia data arrived in the last hour" : "No new Elia data in the last hour"}>
          <span className={cn("size-2 rounded-full", fresh ? "bg-success" : "bg-warning")} aria-hidden />
          {fresh ? "Live" : asOfLabel ? `Data to ${asOfLabel}` : "No data"}
        </span>
        <button
          type="button"
          onClick={() => start(() => router.refresh())}
          className="flex h-full items-center border-l px-2 hover:bg-muted focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
          aria-label="Refresh"
        >
          <RefreshCw className={cn("size-4", pending && "animate-spin")} aria-hidden />
        </button>
      </div>
    </div>
  );
}
