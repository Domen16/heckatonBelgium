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

  return (
    <>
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
      {shown.length === 0 ? (
        <EmptyState icon={filter.unread ? BellOff : Eye} title={filter.unread ? "You're all caught up" : "No alerts yet"}>
          {filter.unread
            ? "No unread alerts. Switch to All to see earlier ones."
            : "Alerts appear here when the change detector finds something your watches follow."}
        </EmptyState>
      ) : (
        <ul className="space-y-3">
          {shown.map((item) => (
            <li key={item.id}>
              <FeedCard item={item} />
            </li>
          ))}
        </ul>
      )}
    </>
  );
}
