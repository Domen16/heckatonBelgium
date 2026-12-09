import Link from "next/link";
import { Bell, CalendarDays, ChevronDown, ChevronUp, Minus, Radar } from "lucide-react";
import type { Shell } from "@/lib/api/models";
import { fmtNumber, fmtUnit, tickerChange } from "@/lib/domain/overview";
import { fmtDateTime } from "@/lib/format";
import { cn } from "@/lib/utils";

export function Brand() {
  return (
    <Link href="/overview" className="flex shrink-0 items-center gap-2.5 rounded-md focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none">
      <span className="flex size-9 items-center justify-center rounded-full border-2 border-primary text-primary">
        <Radar className="size-5" aria-hidden />
      </span>
      <span className="leading-none">
        <span className="block text-[1.05rem] font-bold tracking-tight">MARKET RADAR</span>
        <span className="mt-0.5 hidden text-[0.62rem] font-medium tracking-[0.14em] text-muted-foreground sm:block">ENERGY MARKET INTELLIGENCE</span>
      </span>
    </Link>
  );
}

/** Belgium's flag drawn in CSS (Windows shows flag emoji as letters). Only Belgium has approved data so far. */
export function CountryChip() {
  return (
    <span className="hidden items-center gap-2 text-sm font-semibold lg:flex" title="Belgium (Elia). Other countries need approved sources first.">
      <span className="flex h-4 w-6 overflow-hidden rounded-[3px] ring-1 ring-black/10" aria-hidden>
        <span className="flex-1 bg-black" />
        <span className="flex-1 bg-[#FDDA24]" />
        <span className="flex-1 bg-[#EF3340]" />
      </span>
      BE
    </span>
  );
}

const DIR = { up: ChevronUp, down: ChevronDown, flat: Minus };

/** Latest published quarter-hour values with the change since the quarter-hour before. */
export function Tickers({ tickers }: { tickers: Shell["tickers"] }) {
  return (
    <ul className="hidden h-11 min-w-0 flex-1 flex-wrap items-stretch overflow-hidden 2xl:flex" aria-label={`Latest Elia values${tickers.as_of ? `, ${fmtDateTime(tickers.as_of)}` : ""}`}>
      {tickers.items.map((t) => {
        const ch = tickerChange(t);
        const Icon = ch ? DIR[ch.dir] : null;
        return (
          <li key={t.key} className="h-11 shrink-0 border-l px-4 first:border-l-0 2xl:px-3">
            <p className="text-xs whitespace-nowrap text-muted-foreground">{t.label}</p>
            <p className="flex items-baseline gap-1.5 whitespace-nowrap">
              <span className="text-lg font-semibold tabular-nums">{fmtNumber(t.value, 1)}</span>
              <span className="text-xs text-muted-foreground">{fmtUnit(t.unit)}</span>
              {ch && Icon && (
                <span className={cn("flex items-center text-xs font-medium tabular-nums", ch.dir === "flat" ? "text-muted-foreground" : "text-brand-strong")}>
                  {ch.text}
                  <Icon className="size-3.5" aria-label={ch.dir === "up" ? "up" : ch.dir === "down" ? "down" : "unchanged"} />
                </span>
              )}
            </p>
          </li>
        );
      })}
    </ul>
  );
}

export function AsOf({ at }: { at: string | null }) {
  if (!at) return null;
  return (
    <span className="hidden items-center gap-2 text-sm whitespace-nowrap lg:flex" title="Time of the latest Elia quarter-hour in the database">
      <CalendarDays className="size-4 text-muted-foreground" aria-hidden />
      <span>
        <span className="sr-only">Data as of </span>
        {fmtDateTime(at)}
      </span>
    </span>
  );
}

export function FeedBell({ unread }: { unread: number }) {
  return (
    <Link
      href="/feed"
      className="relative flex size-9 items-center justify-center rounded-full hover:bg-muted focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
      aria-label={unread ? `Feed: ${unread} unread` : "Feed"}
    >
      <Bell className="size-5" aria-hidden />
      {unread > 0 && <span className="absolute top-1.5 right-1.5 size-2.5 rounded-full bg-primary ring-2 ring-appbar" aria-hidden />}
    </Link>
  );
}
