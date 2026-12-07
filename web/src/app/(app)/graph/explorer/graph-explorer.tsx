"use client";

import dynamic from "next/dynamic";
import {
  useMemo,
  useRef,
  useState,
  useSyncExternalStore,
  useTransition,
} from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Box, Expand, List, Network, Orbit, RotateCcw, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { ErrorPanel } from "@/components/error-panel";
import { FactLine } from "@/components/graph/fact-line";
import { GraphCanvas } from "@/components/graph/graph-canvas";
import { GROUPS, type GroupKey } from "@/components/graph/kinds";
import type { EntityDetail, Neighbourhood } from "@/lib/api/models";
import { buildScene, layoutScene, matchNodes } from "@/lib/domain/graph-scene";
import { cn } from "@/lib/utils";
import { AgentPanel, EntityPanel } from "./entity-panel";
import { GraphLegend } from "./graph-legend";
import { GraphList } from "./graph-list";
import { GraphToolbar } from "./graph-toolbar";
import { useEntityDetail } from "./use-entity-detail";

const Graph3D = dynamic(() => import("@/components/graph/graph-3d"), {
  ssr: false,
  loading: () => <Skeleton className="h-full w-full rounded-none" />,
});

export type GraphView = "map" | "3d" | "2d" | "list";
export const GRAPH_VIEWS: {
  key: GraphView;
  label: string;
  icon: typeof Box;
}[] = [
  { key: "map", label: "Topic map", icon: Orbit },
  { key: "3d", label: "Around one", icon: Box },
  { key: "2d", label: "2D graph", icon: Network },
  { key: "list", label: "List", icon: List },
];

const subscribeTheme = (cb: () => void) => {
  const o = new MutationObserver(cb);
  o.observe(document.documentElement, {
    attributes: true,
    attributeFilter: ["class"],
  });
  return () => o.disconnect();
};
export const useIsDark = () =>
  useSyncExternalStore(
    subscribeTheme,
    () => document.documentElement.classList.contains("dark"),
    () => false,
  );

/**
 * The graph screen: toolbar, the 3D / 2D / list view, layers and legend, and the side panel.
 * Remount it (key) when the centre, depth or filter changes: selection then starts from the new centre.
 */
export function GraphExplorer({
  data,
  products,
  initialDetail,
  view,
  canSeeAgents,
}: {
  data: Neighbourhood;
  products: string[];
  initialDetail: EntityDetail | null;
  view: GraphView;
  canSeeAgents: boolean;
}) {
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const [navPending, startNav] = useTransition();
  const [selected, setSelected] = useState<number>(data.center);
  const [selEdge, setSelEdge] = useState<number | null>(null);
  const [query, setQuery] = useState("");
  const [layers, setLayers] = useState<ReadonlySet<GroupKey>>(
    () => new Set(GROUPS.map((g) => g.key)),
  );
  const [resetSignal, setResetSignal] = useState(0);
  const card = useRef<HTMLDivElement>(null);
  const entity = useEntityDetail(initialDetail);
  const dark = useIsDark();

  const base = useMemo(() => buildScene(data), [data]);
  const matches = useMemo(() => matchNodes(base, query), [base, query]);
  const searching = query.trim().length > 0;
  const scene = useMemo(
    () =>
      matches.size
        ? buildScene(data, { keep: new Set([...matches, selected]) })
        : base,
    [data, base, matches, selected],
  );
  const placement = useMemo(() => layoutScene(scene, layers), [scene, layers]);

  const names = useMemo(
    () => new Map([...base.nodes.values()].map((n) => [n.id, n.name])),
    [base],
  );
  const name = (id: number) =>
    names.get(id) ??
    entity.detail?.neighbours.find((n) => n.id === id)?.name ??
    `#${id}`;
  const depth = Number(params.get("depth") ?? data.depth ?? 1);
  const activeProducts = (params.get("products") ?? "")
    .split(",")
    .filter(Boolean);
  const edge =
    selEdge != null ? data.edges.find((e) => e.id === selEdge) : null;
  const agent =
    selected < 0
      ? base.agents.find((a) => base.nodes.get(selected)?.agent === a.agent)
      : null;

  // the 2D view honours the layers too
  const flat = useMemo(() => {
    const keep = new Set(
      data.nodes
        .filter(
          (n) =>
            n.id === data.center ||
            layers.has(n.kind as GroupKey) ||
            !GROUPS.some((g) => g.key === n.kind),
        )
        .map((n) => n.id),
    );
    return {
      nodes: data.nodes.filter((n) => keep.has(n.id)),
      edges: data.edges.filter((e) => keep.has(e.source) && keep.has(e.target)),
    };
  }, [data, layers]);

  function navigate(patch: Record<string, string | null>) {
    const q = new URLSearchParams(params.toString());
    for (const [k, v] of Object.entries(patch)) {
      if (v) q.set(k, v);
      else q.delete(k);
    }
    startNav(() =>
      router.push(`${pathname}?${q.toString()}`, { scroll: false }),
    );
  }

  function select(id: number) {
    setSelected(id);
    setSelEdge(null);
    if (id >= 0) entity.load(id);
  }

  const localHits = [...matches]
    .map((id) => base.nodes.get(id)!)
    .filter(Boolean);

  return (
    <div className="space-y-3">
      <GraphToolbar
        view={view}
        depth={depth}
        products={products}
        activeProducts={activeProducts}
        pending={navPending}
        onNavigate={navigate}
        search={{ local: localHits, onQuery: setQuery, onLocal: select }}
      />

      <div className="grid gap-3 xl:grid-cols-[1fr_24rem]">
        <div
          ref={card}
          className="relative flex flex-col overflow-hidden rounded-xl border bg-card shadow-xs [&:fullscreen]:rounded-none"
        >
          <div className="absolute top-3 right-3 z-10 flex gap-1.5">
            {view === "3d" && (
              <Button
                size="icon-sm"
                variant="outline"
                className="bg-card/90"
                aria-label="Reset the view"
                title="Reset the view"
                onClick={() => setResetSignal((n) => n + 1)}
              >
                <RotateCcw aria-hidden />
              </Button>
            )}
            {view !== "list" && (
              <Button
                size="icon-sm"
                variant="outline"
                className="bg-card/90"
                aria-label="Full screen"
                title="Full screen"
                onClick={() =>
                  document.fullscreenElement
                    ? document.exitFullscreen()
                    : card.current?.requestFullscreen()
                }
              >
                <Expand aria-hidden />
              </Button>
            )}
          </div>
          <div
            className={cn(
              "relative min-h-96 flex-1",
              view === "list"
                ? "lg:max-h-[calc(100dvh-17rem)] lg:overflow-y-auto"
                : "h-[60vh] lg:h-[calc(100dvh-17rem)] [:fullscreen_&]:h-auto",
              view === "3d" &&
                "bg-[radial-gradient(ellipse_at_center,var(--brand-soft)_0%,transparent_65%)]",
            )}
          >
            {view === "3d" && (
              <p className="pointer-events-none absolute bottom-2 left-3 z-10 text-[11px] text-muted-foreground">
                Drag to rotate · scroll to zoom · right-drag to move · click a
                bubble to open it
              </p>
            )}
            {data.nodes.length <= 1 && !data.edges.length ? (
              <p className="p-6 text-sm text-muted-foreground">
                No verified lines match these filters.
              </p>
            ) : view === "3d" ? (
              <Graph3D
                scene={scene}
                placement={placement}
                selected={selected}
                matches={matches}
                searching={searching}
                dark={dark}
                resetSignal={resetSignal}
                onSelect={select}
              />
            ) : view === "2d" ? (
              <GraphCanvas
                nodes={flat.nodes}
                edges={flat.edges}
                center={data.center}
                selectedNode={selected}
                selectedEdge={selEdge}
                onSelectNode={select}
                onSelectEdge={setSelEdge}
              />
            ) : (
              <GraphList
                scene={scene}
                layers={layers}
                matches={searching ? matches : null}
                selected={selected}
                onSelect={select}
                onCenter={(id) => navigate({ entity: String(id) })}
              />
            )}
          </div>
          <GraphLegend
            scene={base}
            layers={layers}
            onLayers={setLayers}
            nodes={data.nodes.length}
            edges={data.edges.length}
            matches={searching ? matches.size : null}
          />
        </div>

        <aside
          className="rounded-xl border bg-card shadow-xs xl:max-h-[calc(100dvh-11rem)] xl:overflow-y-auto"
          aria-live="polite"
        >
          {edge ? (
            <div className="p-4">
              <div className="mb-2 flex items-center justify-between">
                <h2 className="text-sm font-semibold">Line</h2>
                <Button
                  size="icon-xs"
                  variant="ghost"
                  aria-label="Close line"
                  onClick={() => setSelEdge(null)}
                >
                  <X aria-hidden />
                </Button>
              </div>
              <FactLine edge={edge} name={name} onPick={select} />
            </div>
          ) : agent ? (
            <AgentPanel
              work={agent}
              edges={data.edges}
              name={name}
              onPick={select}
              onClose={() => select(data.center)}
              canOpen={canSeeAgents}
            />
          ) : entity.loading && !entity.detail ? (
            <div className="space-y-2 p-4">
              <Skeleton className="h-6 w-40" />
              <Skeleton className="h-4 w-full" />
              <Skeleton className="h-24 w-full" />
            </div>
          ) : entity.error ? (
            <div className="p-4">
              <ErrorPanel message={entity.error} />
            </div>
          ) : entity.detail ? (
            <EntityPanel
              key={entity.detail.id}
              d={entity.detail}
              loading={entity.loading}
              isCenter={entity.detail.id === data.center}
              onCenter={() => navigate({ entity: String(entity.detail!.id) })}
              onClose={
                entity.detail.id !== data.center
                  ? () => select(data.center)
                  : undefined
              }
              onPick={select}
              name={name}
            />
          ) : (
            <p className="p-4 text-sm text-muted-foreground">
              Click a bubble to see its connections and sources.
            </p>
          )}
        </aside>
      </div>
    </div>
  );
}
