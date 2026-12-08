import { api, toResult, unwrap } from "@/lib/api/server";
import type { KgEntity, KgPage, KgSubgraph, KgTypes } from "@/lib/api/kg-models";
import { readFilters, subgraphQuery } from "@/lib/domain/kg";
import { ErrorPanel } from "@/components/error-panel";
import { KgExplorer } from "../explorer/kg-explorer";

type SP = Record<string, string | string[] | undefined>;

/**
 * Explore: one entity and its neighbourhood (1-3 hops), narrowed by entity type, relation type, country, time and
 * verification status. Only the subgraph asked for is loaded, never the whole graph. Filters live in the URL.
 */
export async function ExploreTab({ searchParams }: { searchParams: SP }) {
  const p = new URLSearchParams(Object.entries(searchParams).filter((e): e is [string, string] => typeof e[1] === "string"));
  const f = readFilters(p);
  let centre = f.entity;
  if (!centre) {
    // start where Elia's analysts start: Elia itself
    const r = await toResult(() => unwrap<KgEntity[]>(api().GET("/kg/entities", { params: { query: { q: "Elia", types: "tso", limit: 1 } } })));
    centre = r.ok && r.data[0] ? r.data[0].id : null;
  }
  if (!centre) return <ErrorPanel title="Nothing to explore yet" message="No entity found to start from." />;
  const id = centre;
  const r = await toResult(() =>
    Promise.all([
      unwrap<KgTypes>(api().GET("/kg/types")),
      unwrap<KgSubgraph>(api().GET("/kg/subgraph", { params: { query: subgraphQuery(f, id) } })),
      unwrap<KgPage>(api().GET("/kg/entity/{eid}", { params: { path: { eid: id } } })),
    ]),
  );
  if (!r.ok) return <ErrorPanel title="Could not load this part of the graph" message={r.message} />;
  const [types, data, page] = r.data;
  return <KgExplorer key={p.toString()} filters={{ ...f, entity: data.centre }} types={types} data={data} centrePage={page} />;
}
