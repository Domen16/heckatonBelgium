"use client";

import dynamic from "next/dynamic";
import { useMemo, useRef, useState, useTransition } from "react";
import { Expand, RotateCcw, Search } from "lucide-react";
import type { GraphMap, GraphPath } from "@/lib/api/models";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { layoutTopicMap, matchMap } from "@/lib/domain/topic-map";
import { cn } from "@/lib/utils";
import { getPath } from "../actions";
import { useIsDark } from "./graph-explorer";
import { ViewSwitch } from "./graph-toolbar";
import { ClusterPanel, EntityMapPanel, PathPanel, TopicsPanel } from "./topic-map-panel";

const TopicMap3D = dynamic(() => import("@/components/graph/topic-map-3d"), {
  ssr: false,
  loading: () => <Skeleton className="h-full w-full rounded-none" />,
});

const pairKey = (a: number, b: number) => (a < b ? `${a}-${b}` : `${b}-${a}`);

/**
 * The whole graph as subject clusters. Click a cluster to read what is inside, an entity to see its links,
 * "Why?" on a link (or "Find a connection to…") to trace the verified chain between two entities.
 */
export function TopicMapExplorer({ map, initial, canAsk }: { map: GraphMap; initial: number | null; canAsk: boolean }) {
  const layout = useMemo(() => layoutTopicMap(map), [map]);
  const byId = useMemo(() => new Map(map.nodes.map((n) => [n.id, n])), [map]);
  const [selected, setSelected] = useState<number | null>(initial != null && byId.has(initial) ? initial : null);
  const [cluster, setCluster] = useState<string | null>(null);
  const [path, setPath] = useState<GraphPath | null>(null);
  const [pathError, setPathError] = useState<string | null>(null);
  const [tracing, startTrace] = useTransition();
  const [tracingPair, setTracingPair] = useState<[number, number] | null>(null);
  const [q, setQ] = useState("");
  const [resetSignal, setResetSignal] = useState(0);
  const card = useRef<HTMLDivElement>(null);
  const dark = useIsDark();
  const matches = useMemo(() => matchMap(map, q), [map, q]);

  const select = (id: number) => {
    setSelected(id);
    setCluster(null);
    setPath(null);
    setTracingPair(null);
  };
  const openCluster = (key: string | null) => {
    setCluster(key);
    setSelected(null);
    setPath(null);
    setTracingPair(null);
  };
  const why = (a: number, b: number) => {
    setPathError(null);
    setPath(null);
    setTracingPair([a, b]);
    startTrace(async () => {
      const r = await getPath(a, b);
      if (r.ok) setPath(r.data);
      else setPathError(r.message);
    });
  };
  const pathHighlight = useMemo(() => {
    if (!path?.found) return null;
    const ids = new Set(path.nodes.map((n) => n.id));
    const pairs = new Set(path.hops.map((h) => pairKey(h.from, h.to)));
    return { ids, pairs };
  }, [path]);

  const firstMatch = [...matches][0];
  const common = { map, byId, clusters: layout.clusters, onSelect: select, onCluster: openCluster };

  return (
    <div className="space-y-3">
      <div className="flex flex-col gap-2 lg:flex-row lg:flex-wrap lg:items-center">
        <ViewSwitch view="map" />
        <form
          role="search"
          className="relative lg:w-80"
          onSubmit={(e) => {
            e.preventDefault();
            if (firstMatch != null) select(firstMatch);
          }}
        >
          <Search className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden />
          <input
            type="search"
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder="Find on the map (Enter opens the first)"
            aria-label="Find an entity on the map"
            className="h-9 w-full rounded-md border bg-card pr-3 pl-8 text-sm shadow-xs outline-none focus-visible:ring-2 focus-visible:ring-ring"
          />
        </form>
        {q.trim().length > 1 && (
          <span className="text-xs text-muted-foreground" aria-live="polite">
            {matches.size} match{matches.size === 1 ? "" : "es"}
          </span>
        )}
      </div>

      <div className="grid gap-3 xl:grid-cols-[1fr_26rem]">
        <div ref={card} className="relative flex flex-col overflow-hidden rounded-xl border bg-card shadow-xs [&:fullscreen]:rounded-none">
          <div className="absolute top-3 right-3 z-10 flex gap-1.5">
            <Button
              size="icon-sm"
              variant="outline"
              className="bg-card/90"
              aria-label="Reset the view"
              title="Reset the view"
              onClick={() => {
                openCluster(null);
                setSelected(null);
                setResetSignal((n) => n + 1);
              }}
            >
              <RotateCcw aria-hidden />
            </Button>
            <Button
              size="icon-sm"
              variant="outline"
              className="bg-card/90"
              aria-label="Full screen"
              title="Full screen"
              onClick={() => (document.fullscreenElement ? document.exitFullscreen() : card.current?.requestFullscreen())}
            >
              <Expand aria-hidden />
            </Button>
          </div>
          <div className="relative h-[62vh] min-h-96 flex-1 bg-[radial-gradient(ellipse_at_center,var(--brand-soft)_0%,transparent_70%)] lg:h-[calc(100dvh-15rem)] [:fullscreen_&]:h-auto">
            <p className="pointer-events-none absolute bottom-2 left-3 z-10 text-[11px] text-muted-foreground">
              Drag to rotate · scroll to zoom · right-drag to move · click a subject or a bubble
            </p>
            <TopicMap3D
              map={map}
              layout={layout}
              selected={selected}
              cluster={cluster}
              path={pathHighlight}
              matches={matches}
              dark={dark}
              resetSignal={resetSignal}
              onSelect={select}
              onCluster={openCluster}
            />
          </div>
        </div>

        <aside
          aria-label="Details"
          className={cn("overflow-y-auto rounded-xl border bg-card shadow-xs xl:h-[calc(100dvh-15rem)]")}
        >
          {tracingPair || path ? (
            <PathPanel
              path={path}
              pending={tracing}
              error={pathError}
              canAsk={canAsk}
              onSelect={select}
              onClose={() => {
                setPath(null);
                setTracingPair(null);
              }}
            />
          ) : selected != null ? (
            <EntityMapPanel {...common} id={selected} onWhy={why} onClose={() => setSelected(null)} />
          ) : cluster ? (
            <ClusterPanel {...common} cluster={cluster} canAsk={canAsk} />
          ) : (
            <TopicsPanel {...common} />
          )}
        </aside>
      </div>
    </div>
  );
}
