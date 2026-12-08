import type { Metadata } from "next";
import { Compass, Gauge, GitMerge, ListChecks, Network, ShieldX } from "lucide-react";
import { can, getMe } from "@/lib/api/server";
import { PageHeader } from "@/components/page-header";
import { MadeBy } from "@/components/agents/made-by";
import { UnderlineTabs } from "@/components/underline-tabs";
import { GraphTab } from "./tabs/graph-tab";
import type { GraphView } from "./explorer/graph-explorer";
import { MergesTab } from "./tabs/merges-tab";
import { RejectedTab } from "./tabs/rejected-tab";
import { ReviewTab } from "./tabs/review-tab";
import { ExploreTab } from "./tabs/explore-tab";
import { QualityTab } from "./tabs/quality-tab";

export const metadata: Metadata = { title: "Knowledge graph" };

const TABS = [
  { key: "graph", label: "Graph", icon: Network },
  { key: "explore", label: "Explore", icon: Compass },
  { key: "review", label: "Review queue", icon: ListChecks },
  { key: "merges", label: "Merge log", icon: GitMerge },
  { key: "rejected", label: "Refused lines", icon: ShieldX },
  { key: "quality", label: "Quality", icon: Gauge },
] as const;
type Tab = (typeof TABS)[number]["key"];

const str = (v: string | string[] | undefined) => (typeof v === "string" ? v : undefined);

/** Picks the tab from the URL; each tab loads its own data and handles its own errors. */
export default async function GraphPage({ searchParams }: PageProps<"/graph">) {
  const sp = await searchParams;
  const tab: Tab = TABS.find((t) => t.key === sp.tab)?.key ?? "graph";
  const me = await getMe();
  const depth = Math.max(1, Math.min(3, Number(str(sp.depth)) || 1));
  // the topic map is the default; a link that names one entity (wiki, search) opens the view around it
  const views: GraphView[] = ["map", "3d", "2d", "list"];
  const view: GraphView = views.find((v) => v === sp.view) ?? (sp.entity ? "3d" : "map");

  return (
    <div data-full>
      <PageHeader
        title="Knowledge Graph"
        description={
          <>
            Explore how publishers, markets, rules, companies and agents are connected through verified facts. Every line quotes an approved source.
            <MadeBy agents={["graph", "resolver", "companies"]} linkable={can(me, "manage_users")} className="mt-2" />
          </>
        }
      />
      <UnderlineTabs
        label="Graph views"
        tabs={TABS.map((t) => ({ href: t.key === "graph" ? "/graph" : `/graph?tab=${t.key}`, label: t.label, icon: t.icon, active: t.key === tab }))}
      />
      {tab === "graph" && (
        <GraphTab
          entity={str(sp.entity) ?? "CREG"}
          depth={depth}
          products={str(sp.products)}
          view={view}
          canSeeAgents={can(me, "manage_users")}
          canAsk={can(me, "ask")}
          focus={Number(str(sp.focus)) || null}
        />
      )}
      {tab === "explore" && <ExploreTab searchParams={sp} />}
      {tab === "review" && <ReviewTab canDecide={can(me, "approve")} />}
      {tab === "merges" && <MergesTab canUndo={can(me, "approve")} />}
      {tab === "rejected" && <RejectedTab />}
      {tab === "quality" && <QualityTab />}
    </div>
  );
}
