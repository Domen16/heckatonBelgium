import { BellRing, Building2, Eye, Layers } from "lucide-react";
import type { FeedItem, Severity } from "@/lib/api/models";
import { ruleLabel } from "@/lib/domain/rules";
import { Panel } from "@/components/panel";
import { SeverityBadge } from "@/components/severity-badge";

function Counts({ rows, total }: { rows: [string, number][]; total: number }) {
  if (rows.length === 0) return <p className="text-xs text-muted-foreground">No alerts yet.</p>;
  return (
    <ul className="space-y-1.5">
      {rows.map(([label, n]) => (
        <li key={label} className="text-xs">
          <span className="flex justify-between gap-2">
            <span className="truncate" title={label}>{label}</span>
            <span className="shrink-0 font-semibold tabular-nums">{n}</span>
          </span>
          <span className="mt-0.5 block h-1.5 rounded-full bg-muted" aria-hidden>
            <span className="block h-full rounded-full bg-primary/70" style={{ width: `${Math.max((n / Math.max(total, 1)) * 100, 3)}%` }} />
          </span>
        </li>
      ))}
    </ul>
  );
}

function tally(items: FeedItem[], key: (i: FeedItem) => string, top = 6): [string, number][] {
  const m = new Map<string, number>();
  for (const i of items) m.set(key(i), (m.get(key(i)) ?? 0) + 1);
  return [...m.entries()].sort((a, b) => b[1] - a[1]).slice(0, top);
}

/** The left rail of the feed: how much there is, how severe, of what kind, from which watch and publisher. */
export function FeedSummary({ items, counts, unread }: { items: FeedItem[]; counts: Record<Severity, number>; unread: number }) {
  const total = items.length;
  return (
    <div className="space-y-4">
      <Panel title="At a glance" icon={BellRing}>
        <div className="grid grid-cols-2 gap-2">
          <div className="rounded-md border bg-surface p-2.5">
            <p className="text-[0.7rem] text-muted-foreground">Alerts</p>
            <p className="text-xl font-semibold tabular-nums">{items.length}</p>
          </div>
          <div className="rounded-md border bg-surface p-2.5">
            <p className="text-[0.7rem] text-muted-foreground">Unread</p>
            <p className="text-xl font-semibold tabular-nums">{unread}</p>
          </div>
        </div>
        <ul className="mt-3 space-y-1.5">
          {(["major", "notable", "info"] as Severity[]).map((s) => (
            <li key={s} className="flex items-center justify-between text-sm">
              <SeverityBadge severity={s} />
              <span className="font-semibold tabular-nums">{counts[s]}</span>
            </li>
          ))}
        </ul>
      </Panel>
      <Panel title="By kind" icon={Layers}>
        <Counts rows={tally(items, (i) => ruleLabel(i.rule))} total={total} />
      </Panel>
      <Panel title="By watch" icon={Eye}>
        <Counts rows={tally(items, (i) => i.watch_name)} total={total} />
      </Panel>
      <Panel title="By publisher" icon={Building2}>
        <Counts rows={tally(items, (i) => i.publisher ?? "Market data")} total={total} />
      </Panel>
    </div>
  );
}
