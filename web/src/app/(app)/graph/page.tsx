import type { Metadata } from "next";
import { GitMerge, ListChecks, Network, ShieldX } from "lucide-react";
import { can, getMe } from "@/lib/api/server";
import { PageHeader } from "@/components/page-header";
import { UnderlineTabs } from "@/components/underline-tabs";
import { GraphTab } from "./tabs/graph-tab";
import type { GraphView } from "./explorer/graph-explorer";
import { MergesTab } from "./tabs/merges-tab";
import { RejectedTab } from "./tabs/rejected-tab";
import { ReviewTab } from "./tabs/review-tab";

export const metadata: Metadata = { title: "Knowledge graph" };

const TABS = [
  { key: "graph", label: "Graph", icon: Network },
  { key: "review", label: "Review queue", icon: ListChecks },
  { key: "merges", label: "Merge log", icon: GitMerge },
  { key: "rejected", label: "Refused lines", icon: ShieldX },
] as const;
type Tab = (typeof TABS)[number]["key"];

const str = (v: string | string[] | undefined) => (typeof v === "string" ? v : undefined);

/** Picks the tab from the URL; each tab loads its own data and handles its own errors. */
export default async function GraphPage({ searchParams }: PageProps<"/graph">) {
  const sp = await searchParams;
  const tab: Tab = TABS.find((t) => t.key === sp.tab)?.key ?? "graph";
  const me = await getMe();
  const depth = Math.max(1, Math.min(3, Number(str(sp.depth)) || 1));
  const view: GraphView = sp.view === "2d" || sp.view === "list" ? sp.view : "3d";

  return (
    <div data-full>
      <PageHeader
        title="Knowledge Graph"
        description="Explore how publishers, markets, rules, companies and agents are connected through verified facts. Every line quotes an approved source."
      />
      <UnderlineTabs
        label="Graph views"
        tabs={TABS.map((t) => ({ href: t.key === "graph" ? "/graph" : `/graph?tab=${t.key}`, label: t.label, icon: t.icon, active: t.key === tab }))}
      />
      {tab === "graph" && (
        <GraphTab entity={str(sp.entity) ?? "CREG"} depth={depth} products={str(sp.products)} view={view} canSeeAgents={can(me, "manage_users")} />
      )}
      {tab === "review" && <ReviewTab canDecide={can(me, "approve")} />}
      {tab === "merges" && <MergesTab canUndo={can(me, "approve")} />}
      {tab === "rejected" && <RejectedTab />}
    </div>
  );
}
