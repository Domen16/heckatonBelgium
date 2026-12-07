import Link from "next/link";
import { Bell, Mail, MessageSquare, Pencil } from "lucide-react";
import type { Watch } from "@/lib/api/models";
import { Button } from "@/components/ui/button";
import { SeverityBadge } from "@/components/severity-badge";
import { ruleLabel } from "@/lib/domain/rules";
import { timeAgo } from "@/lib/format";
import { cn } from "@/lib/utils";
import { WatchToggle } from "./watch-toggle";

const CHANNEL = { feed: { icon: Bell, label: "Feed" }, email: { icon: Mail, label: "Email" }, teams: { icon: MessageSquare, label: "Teams" } };
const TIMING = { instant: "right away", daily: "daily", weekly: "weekly" };

/** One watch: how it delivers, what it filters on, an on/off switch and an edit link. */
export function WatchCard({ w }: { w: Watch }) {
  const ch = CHANNEL[w.channel] ?? CHANNEL.feed;
  const overrides = Object.entries(w.overrides ?? {});
  return (
    <article className={cn("flex h-full flex-col rounded-lg border bg-card p-4 shadow-xs", !w.active && "opacity-70")}>
      <header className="flex items-start gap-2">
        <div className="min-w-0 flex-1">
          <h2 className="truncate font-semibold">{w.name}</h2>
          <p className="mt-0.5 flex flex-wrap items-center gap-x-2 text-xs text-muted-foreground">
            <span className="flex items-center gap-1">
              <ch.icon className="size-3.5" aria-hidden /> {ch.label}, {TIMING[w.timing]}
            </span>
            <span aria-hidden>·</span>
            <span>
              {w.notifications} alert{w.notifications === 1 ? "" : "s"} so far
            </span>
            <span aria-hidden>·</span>
            <span>updated {timeAgo(w.updated_at)}</span>
          </p>
        </div>
        <WatchToggle id={w.id} active={w.active} name={w.name} />
      </header>
      <dl className="mt-3 space-y-1.5">
        <FilterRow label="Severity">
          <span className="flex items-center gap-1 text-xs">
            <SeverityBadge severity={w.min_severity} /> and up
          </span>
        </FilterRow>
        <ChipRow label="Rules" items={w.rules.map(ruleLabel)} all="every rule" />
        <ChipRow label="Publishers" items={w.publishers} all="all approved sources" />
        <ChipRow label="Topics" items={w.topics} all="any topic" />
        <ChipRow label="Regions" items={[...w.regions, ...w.products]} all="anywhere" />
        {overrides.length > 0 && <ChipRow label="Thresholds" items={overrides.map(([k, v]) => `${k.replace(/_/g, " ")} ${v}`)} all="" />}
      </dl>
      <footer className="mt-auto flex justify-end pt-3">
        <Button asChild variant="ghost" size="sm">
          <Link href={`/watches/${w.id}`}>
            <Pencil aria-hidden /> Edit
          </Link>
        </Button>
      </footer>
    </article>
  );
}

function FilterRow({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex flex-wrap items-baseline gap-1">
      <dt className="w-20 shrink-0 text-xs text-muted-foreground">{label}</dt>
      <dd className="flex flex-1 flex-wrap gap-1">{children}</dd>
    </div>
  );
}

/** Chips for a filter list; an empty list means "everything", shown as `all`. */
function ChipRow({ label, items, all }: { label: string; items: string[]; all: string }) {
  return (
    <FilterRow label={label}>
      {items.length ? (
        items.map((i) => (
          <span key={i} className="rounded bg-muted px-1.5 py-0.5 text-xs">
            {i}
          </span>
        ))
      ) : (
        <span className="text-xs text-muted-foreground italic">{all}</span>
      )}
    </FilterRow>
  );
}
