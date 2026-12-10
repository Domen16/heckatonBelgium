import type { Metadata } from "next";
import { BellOff, Eye } from "lucide-react";
import { api, can, getMe, toResult, unwrap } from "@/lib/api/server";
import type { FeedItem, Severity } from "@/lib/api/models";
import { PageHeader } from "@/components/page-header";
import { MadeBy } from "@/components/agents/made-by";
import { EmptyState } from "@/components/empty-state";
import { ErrorPanel } from "@/components/error-panel";
import { MarkAllReadButton } from "./feed-buttons";
import { FeedCard } from "./feed-card";
import { FeedFilters, SEVERITIES, parseFeedFilter } from "./feed-filters";
import { FeedSummary } from "./feed-summary";
import { ruleLabel } from "@/lib/domain/rules";
import { SeverityBadge } from "@/components/severity-badge";

export const metadata: Metadata = { title: "Feed" };

export default async function FeedPage({ searchParams }: PageProps<"/feed">) {
  const filter = parseFeedFilter(await searchParams);
  const me = await getMe();
  const r = await toResult(() =>
    unwrap<FeedItem[]>(api().GET("/feed", { params: { query: { unread: filter.unread === "1", limit: 200 } } })),
  );
  if (!r.ok) return <ErrorPanel title="Could not load your feed" message={r.message} />;

  const items = r.data;
  const counts = Object.fromEntries(SEVERITIES.map((s) => [s, items.filter((i) => i.severity === s).length])) as Record<Severity, number>;
  const unread = items.filter((i) => !i.read_at).length;
  const shown = filter.severity ? items.filter((i) => i.severity === filter.severity) : items;

  // one section per kind of alert, the most severe kind first, so the feed reads as divided blocks, not one list
  const RANK: Record<Severity, number> = { major: 0, notable: 1, info: 2 };
  const groups = new Map<string, FeedItem[]>();
  for (const i of shown) groups.set(i.rule, [...(groups.get(i.rule) ?? []), i]);
  const sections = [...groups.entries()].sort(
    (a, b) => Math.min(...a[1].map((i) => RANK[i.severity])) - Math.min(...b[1].map((i) => RANK[i.severity])) || b[1].length - a[1].length,
  );

  return (
    <div data-full>
      <PageHeader
        title="Feed"
        description={
          <>
            Alerts from your watches, most severe first. Every alert links to the approved source it came from.
            <MadeBy agents={["detector", "delivery"]} linkable={can(me, "manage_users")} className="mt-2" />
          </>
        }
        actions={<MarkAllReadButton disabled={unread === 0} />}
      />
      <FeedFilters filter={filter} total={items.length} counts={counts} unread={unread} />
      <div className="grid items-start gap-4 lg:grid-cols-[18rem_minmax(0,1fr)]">
        <FeedSummary items={items} counts={counts} unread={unread} />
        <div className="min-w-0">
      {shown.length === 0 ? (
        <EmptyState icon={filter.unread ? BellOff : Eye} title={filter.unread ? "You're all caught up" : "No alerts yet"}>
          {filter.unread
            ? "No unread alerts. Switch to All to see earlier ones."
            : "Alerts appear here when the change detector finds something your watches follow."}
        </EmptyState>
      ) : (
        <div className="space-y-4">
          {sections.map(([rule, list]) => {
            const worst = list.reduce((w, i) => (RANK[i.severity] < RANK[w] ? i.severity : w), "info" as Severity);
            const fresh = list.filter((i) => !i.read_at).length;
            return (
              <section key={rule} className="rounded-lg border bg-surface p-3">
                <header className="mb-3 flex items-center gap-2">
                  <h2 className="text-sm font-semibold">{ruleLabel(rule)}</h2>
                  <SeverityBadge severity={worst} />
                  <span className="text-xs text-muted-foreground">
                    {list.length} alert{list.length === 1 ? "" : "s"}{fresh ? ` · ${fresh} unread` : ""}
                  </span>
                </header>
                <ul className="grid gap-3 xl:grid-cols-2">
                  {list.map((item) => (
                    <li key={item.id} className="min-w-0">
                      <FeedCard item={item} />
                    </li>
                  ))}
                </ul>
              </section>
            );
          })}
        </div>
      )}
        </div>
      </div>
    </div>
  );
}
