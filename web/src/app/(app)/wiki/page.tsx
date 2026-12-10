import type { Metadata } from "next";
import { Search } from "lucide-react";
import type { SearchType } from "@/lib/api/models";
import { PageHeader } from "@/components/page-header";
import { UnderlineTabs } from "@/components/underline-tabs";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { GROUPS } from "@/components/graph/kinds";
import { TYPE_LABEL } from "@/lib/wiki-links";
import { BrowseAlerts, BrowseCompare, BrowseStakeholders, BrowseConsultations, BrowseDocuments, BrowseEntities, BrowseMarkets, BrowseSources, BrowseTopics, SearchResults } from "./browse";

export const metadata: Metadata = { title: "Wiki" };

const TABS = [
  { key: "entities", label: "Entities" },
  { key: "topics", label: "Topics" },
  { key: "markets", label: "Markets" },
  { key: "compare", label: "BE vs neighbours" },
  { key: "stakeholders", label: "Stakeholders" },
  { key: "consultations", label: "Consultations" },
  { key: "documents", label: "Documents" },
  { key: "alerts", label: "Alerts" },
  { key: "sources", label: "Sources" },
] as const;
type Tab = (typeof TABS)[number]["key"];

const str = (v: string | string[] | undefined) => (typeof v === "string" && v.trim() ? v.trim() : undefined);

/**
 * The wiki: a page for every entity, topic, market series, document, alert and source, all linked to each
 * other. ?q= searches everything at once; otherwise the tabs browse one kind of page.
 */
export default async function WikiHome({ searchParams }: PageProps<"/wiki">) {
  const sp = await searchParams;
  const q = str(sp.q)?.slice(0, 200);
  const tab: Tab = TABS.find((t) => t.key === sp.tab)?.key ?? "entities";
  const kind = GROUPS.find((g) => g.key === sp.kind)?.key;
  const type = (Object.keys(TYPE_LABEL) as SearchType[]).find((t) => t === sp.type);

  return (
    <div data-full>
      <PageHeader
        title="Wiki"
        description="A page for every entity, topic, market, document, alert and source, linked to each other. Every fact quotes an approved source."
      />
      <form action="/wiki" className="mb-4 flex max-w-2xl gap-2" role="search">
        <Input name="q" defaultValue={q} placeholder="Search all data, e.g. hydrogen, aFRR tender, CREG tariffs" aria-label="Search all data" autoFocus={!!q} />
        <Button type="submit">
          <Search aria-hidden /> Search
        </Button>
      </form>
      {q ? (
        <SearchResults q={q} type={type} />
      ) : (
        <>
          <UnderlineTabs
            label="Browse the wiki"
            tabs={TABS.map((t) => ({ href: t.key === "entities" ? "/wiki" : `/wiki?tab=${t.key}`, label: t.label, active: t.key === tab }))}
          />
          <div className="mt-4">
            {tab === "entities" && <BrowseEntities kind={kind} />}
            {tab === "topics" && <BrowseTopics />}
            {tab === "markets" && <BrowseMarkets />}
            {tab === "compare" && <BrowseCompare market={str(sp.market)} />}
            {tab === "stakeholders" && <BrowseStakeholders neutral={sp.neutral === "1"} />}
            {tab === "consultations" && <BrowseConsultations />}
            {tab === "documents" && <BrowseDocuments />}
            {tab === "alerts" && <BrowseAlerts />}
            {tab === "sources" && <BrowseSources />}
          </div>
        </>
      )}
    </div>
  );
}
