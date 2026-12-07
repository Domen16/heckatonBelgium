"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { Canvas } from "@react-three/fiber";
import { Html, Line, OrbitControls } from "@react-three/drei";
import { AdditiveBlending } from "three";
import type { OrbitControls as OrbitControlsImpl } from "three-stdlib";
import type { GraphMap, MapNode } from "@/lib/api/models";
import { arc, bubbleRadius, type SceneNode, type Vec3 } from "@/lib/domain/graph-scene";
import type { MapCluster, MapLayout } from "@/lib/domain/topic-map";
import { fmtShortDate } from "@/lib/format";
import { cn } from "@/lib/utils";
import { Bubble, FocusRig } from "./graph-3d";
import { groupStyle, isGroupKey } from "./kinds";

interface Props {
  map: GraphMap;
  layout: MapLayout;
  selected: number | null;
  cluster: string | null;
  /** the chain being explained: its entities and its steps (pairs) */
  path: { ids: ReadonlySet<number>; pairs: ReadonlySet<string> } | null;
  matches: ReadonlySet<number>;
  dark: boolean;
  resetSignal: number;
  onSelect: (id: number) => void;
  onCluster: (key: string) => void;
}

const pairKey = (a: number, b: number) => (a < b ? `${a}-${b}` : `${b}-${a}`);
export { pairKey };

const asScene = (n: MapNode): SceneNode => ({
  id: n.id,
  kind: isGroupKey(n.kind) ? n.kind : "document",
  name: n.name,
  lines: n.lines,
  country: n.country,
  alert: n.alert,
  agent: null,
});

/**
 * The whole knowledge graph as subject clusters floating apart in 3D. Each cluster is a soft lobe with a
 * card (name, size, what is inside, latest date); bubbles keep their colour by kind; entities tied to two
 * subjects float between those clusters. Facts are solid lines, "named together in documents" dashed.
 * Selecting an entity or a chain lights it up and dims the rest.
 */
export default function TopicMap3D({ map, layout, selected, cluster, path, matches, dark, resetSignal, onSelect, onCluster }: Props) {
  const controls = useRef<OrbitControlsImpl>(null);
  const [hover, setHover] = useState<number | null>(null);
  const [spin, setSpin] = useState(true);
  const far = layout.extent;
  const home = useMemo<Vec3>(() => {
    // the whole shell inside the 40° field of view, seen a little from above
    const d = far * 2.9 + 8;
    return [0, d * 0.25, d * 0.97];
  }, [far]);

  useEffect(() => {
    const c = controls.current;
    if (!c || !resetSignal) return;
    c.object.position.set(...home);
    c.target.set(0, 0, 0);
    c.update();
    setSpin(true);
  }, [resetSignal, home]);

  const byId = useMemo(() => new Map(map.nodes.map((n) => [n.id, n])), [map]);
  const neighbours = useMemo(() => {
    const m = new Map<number, Set<number>>();
    for (const l of map.links) {
      if (!m.has(l.source)) m.set(l.source, new Set());
      if (!m.has(l.target)) m.set(l.target, new Set());
      m.get(l.source)!.add(l.target);
      m.get(l.target)!.add(l.source);
    }
    return m;
  }, [map]);

  const focus = hover ?? selected;
  const searching = matches.size > 0;
  // what stays bright: the chain, or the focused entity and its neighbours, or the chosen cluster
  const lit = (id: number) => {
    if (path) return path.ids.has(id);
    if (focus != null) return id === focus || !!neighbours.get(focus)?.has(id);
    if (searching) return matches.has(id);
    if (cluster) return byId.get(id)?.topic === cluster;
    return true;
  };
  const labelled = useMemo(() => {
    const s = new Set<number>();
    for (const c of layout.clusters) c.top.slice(0, c.count > 12 ? 2 : 1).forEach((n) => s.add(n.id));
    return s;
  }, [layout]);
  const clusterAt = useMemo(() => new Map(layout.clusters.map((c) => [c.key, c])), [layout]);
  // between subjects, the overview draws one bundle per pair (thicker = more links), not every line
  const bundles = useMemo(() => {
    const m = new Map<string, { a: string; b: string; n: number }>();
    for (const l of map.links) {
      const a = byId.get(l.source)?.topic;
      const b = byId.get(l.target)?.topic;
      if (!a || !b || a === b) continue;
      const k = a < b ? `${a}|${b}` : `${b}|${a}`;
      const e = m.get(k) ?? { a, b, n: 0 };
      e.n += 1;
      m.set(k, e);
    }
    return [...m.values()];
  }, [map, byId]);
  const overview = focus == null && !path && !searching;
  const target: Vec3 | null =
    selected != null ? (layout.pos.get(selected) ?? null) : cluster ? (clusterAt.get(cluster)?.at ?? null) : null;

  return (
    <Canvas
      camera={{ position: home, fov: 40, near: 0.5, far: far * 16 }}
      dpr={[1, 2]}
      onPointerMissed={() => setHover(null)}
      fallback={<p className="p-6 text-sm text-muted-foreground">The 3D map needs WebGL. Use the list view instead.</p>}
      aria-label={`Topic map: ${map.nodes.length} entities in ${layout.clusters.length} subject clusters, ${map.links.length} links. The side panel and the list view give the same content as text.`}
    >
      {/* drei's first <Html> of a canvas can stay empty (seen with React 19.3): this empty one takes that slot */}
      <Html position={[0, -900, 0]} style={{ display: "none" }}>
        <span />
      </Html>
      <ambientLight intensity={dark ? 0.75 : 1.25} />
      <hemisphereLight args={[dark ? "#6a6a80" : "#ffffff", dark ? "#101014" : "#efe7df", 0.7]} />
      <directionalLight position={[30, 40, 30]} intensity={dark ? 1.1 : 1.3} />

      {layout.clusters.map((c) => (
        <ClusterLobe
          key={c.key}
          c={c}
          dark={dark}
          active={cluster === c.key}
          faded={(cluster != null && cluster !== c.key) || path != null || focus != null}
          onClick={() => onCluster(c.key)}
        />
      ))}

      {overview &&
        bundles.map((bd) => {
          const a = clusterAt.get(bd.a);
          const b = clusterAt.get(bd.b);
          if (!a || !b) return null;
          const touches = cluster != null && (bd.a === cluster || bd.b === cluster);
          return (
            <Line
              key={`${bd.a}|${bd.b}`}
              points={arc(a.at, b.at, Math.min(8, 1 + dist(a.at, b.at) * 0.1), 32)}
              color={touches ? (dark ? "#ffb35c" : "#d9480f") : dark ? "#9a9ab0" : "#a08c78"}
              lineWidth={Math.min(7, 0.8 + Math.log2(bd.n + 1) * 1.2)}
              transparent
              opacity={cluster != null && !touches ? 0.06 : touches ? 0.75 : 0.32}
            />
          );
        })}

      {map.links.map((l) => {
        const a = layout.pos.get(l.source);
        const b = layout.pos.get(l.target);
        if (!a || !b) return null;
        const onPath = path?.pairs.has(pairKey(l.source, l.target)) ?? false;
        // while a chain is shown, only the chain is bright
        const touches = !path && focus != null && (l.source === focus || l.target === focus);
        const cross = byId.get(l.source)?.topic !== byId.get(l.target)?.topic;
        // in the overview, lines between subjects are drawn as bundles above; only a focus shows them one by one
        if (cross && overview && !(cluster != null && (byId.get(l.source)?.topic === cluster || byId.get(l.target)?.topic === cluster))) return null;
        const bright = onPath || touches;
        const quiet = (path && !onPath) || (focus != null && !touches) || (cluster != null && !cross && byId.get(l.source)?.topic !== cluster);
        const base = dark ? "#8a8a96" : "#a59d95";
        return (
          <Line
            key={pairKey(l.source, l.target)}
            points={cross ? arc(a, b, Math.min(6, 1 + dist(a, b) * 0.12), 28) : [a, b]}
            color={onPath ? (dark ? "#ffb35c" : "#d9480f") : bright ? (dark ? "#e5e5ea" : "#3b3b44") : base}
            lineWidth={onPath ? 3.5 : bright ? 2 : l.kind === "fact" ? 1 : 0.8}
            dashed={l.kind === "shared_documents"}
            dashSize={0.6}
            gapSize={0.4}
            transparent
            opacity={bright ? 1 : quiet ? 0.05 : cross ? 0.28 : 0.4}
          />
        );
      })}

      {map.nodes.map((n) => {
        const at = layout.pos.get(n.id);
        if (!at) return null;
        const on = lit(n.id);
        const matched = searching && matches.has(n.id);
        const bridge = layout.bridges.has(n.id);
        return (
          <Bubble
            key={n.id}
            node={asScene(n)}
            at={at}
            r={bubbleRadius(n.lines) * (bridge ? 1.1 : 1)}
            dark={dark}
            selected={selected === n.id || (path?.ids.has(n.id) ?? false)}
            hovered={hover === n.id}
            dim={!on}
            matched={matched}
            label={
              hover === n.id ||
              selected === n.id ||
              matched ||
              (path?.ids.has(n.id) ?? false) ||
              (focus != null && on && (neighbours.get(focus)?.size ?? 0) <= 12) ||
              (cluster != null && n.topic === cluster && on && (clusterAt.get(cluster)?.count ?? 0) <= 24) ||
              (overview && !cluster && labelled.has(n.id) && n.lines >= 25)
            }
            onSelect={onSelect}
            onHover={setHover}
          />
        );
      })}

      <OrbitControls
        ref={controls}
        makeDefault
        enableDamping
        dampingFactor={0.08}
        autoRotate={spin && selected == null && !cluster && !path && hover == null}
        autoRotateSpeed={0.35}
        minDistance={4}
        maxDistance={far * 6 + 30}
        onStart={() => setSpin(false)}
      />
      <FocusRig target={target} />
    </Canvas>
  );
}

const dist = (a: Vec3, b: Vec3) => Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]);

/** A subject's lobe and its card: name, size, what kinds are inside, the latest date. Click to open it. */
function ClusterLobe({ c, dark, active, faded, onClick }: { c: MapCluster; dark: boolean; active: boolean; faded: boolean; onClick: () => void }) {
  const glow = dark ? "#9a9ab0" : "#c9b8a6";
  return (
    <group>
      <mesh position={c.at} onClick={(e) => (e.stopPropagation(), onClick())}>
        <sphereGeometry args={[c.r, 36, 24]} />
        <meshBasicMaterial
          color={active ? (dark ? "#ffb35c" : "#e8590c") : glow}
          transparent
          opacity={active ? 0.1 : faded ? 0.025 : dark ? 0.06 : 0.08}
          depthWrite={false}
          blending={dark ? AdditiveBlending : undefined}
        />
      </mesh>
      <Html position={[c.at[0], c.at[1] + c.r + 0.8, c.at[2]]} center zIndexRange={[40, 32]} style={{ opacity: faded && !active ? 0.45 : 1 }}>
        <button
          type="button"
          onClick={onClick}
          className={cn(
            "cursor-pointer rounded-full border bg-card/92 px-2.5 py-0.5 text-left whitespace-nowrap shadow-sm backdrop-blur-sm transition hover:border-primary",
            active && "rounded-xl border-primary px-3 py-1.5 ring-2 ring-primary/40",
          )}
        >
          <span className={cn("flex items-baseline gap-1.5 font-semibold", active ? "text-sm" : "text-xs")}>
            {c.name.replace(/ \(.*\)$/, "")}
            <span className="font-normal text-muted-foreground tabular-nums">{c.count}</span>
          </span>
          <span className={cn("mt-0.5 items-center gap-2 text-[11px] text-muted-foreground", active ? "flex" : "hidden")}>
            {c.kinds.slice(0, 4).map((k) => (
              <span key={k.kind} className="flex items-center gap-1 tabular-nums">
                <span className="size-2 rounded-full" style={{ background: `var(--kind-${k.kind})` }} aria-hidden />
                {k.count} <span className="sr-only">{groupStyle(k.kind).label}</span>
              </span>
            ))}
            {c.latest && <span>· {fmtShortDate(c.latest)}</span>}
          </span>
        </button>
      </Html>
    </group>
  );
}
