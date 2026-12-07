import { api, toResult, unwrap } from "@/lib/api/server";
import type { EntityDetail, EntitySummary, Neighbourhood } from "@/lib/api/models";
import { ErrorPanel } from "@/components/error-panel";
import { GraphExplorer, type GraphView } from "../explorer/graph-explorer";

export interface GraphQuery {
  entity: string;
  depth: number;
  products?: string;
  view: GraphView;
  canSeeAgents: boolean;
}

export async function GraphTab({ entity, depth, products, view, canSeeAgents }: GraphQuery) {
  const r = await toResult(() =>
    Promise.all([
      unwrap<Neighbourhood>(api().GET("/graph/neighbourhood", { params: { query: { entity, depth, products: products || null } } })),
      unwrap<EntitySummary[]>(api().GET("/graph/entities", { params: { query: { kind: "product", limit: 20 } } })),
    ]),
  );
  if (!r.ok) return <ErrorPanel title="Could not load the graph" message={r.message} />;
  const [data, productList] = r.data;
  // the side panel opens on the centre; if its detail fails, the panel simply starts empty
  const detail = await toResult(() => unwrap<EntityDetail>(api().GET("/graph/entity/{eid}", { params: { path: { eid: data.center } } })));
  return (
    <GraphExplorer
      key={`${data.center}-${depth}-${products ?? ""}`}
      data={data}
      products={productList.map((p) => p.name)}
      initialDetail={detail.ok ? detail.data : null}
      view={view}
      canSeeAgents={canSeeAgents}
    />
  );
}
