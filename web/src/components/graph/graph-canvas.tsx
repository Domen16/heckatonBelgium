"use client";

import { useMemo, useRef, useState } from "react";
import { forceCollide, forceLink, forceManyBody, forceSimulation, forceX, forceY, type SimulationNodeDatum } from "d3-force";
import { Maximize2, Minus, Plus } from "lucide-react";
import { Button } from "@/components/ui/button";
import type { GraphEdge, GraphNode } from "@/lib/api/models";
import { kindStyle, predicateLabel } from "./kinds";

type SimNode = GraphNode & SimulationNodeDatum & { r: number };
type SimLink = { id: number; source: SimNode; target: SimNode; edge: GraphEdge };

const radius = (lines: number) => Math.min(24, 6 + Math.sqrt(lines) * 2.6);
const short = (s: string, n = 26) => (s.length > n ? s.slice(0, n - 1) + "…" : s);

/** Static force layout (computed once per data set) with pan and zoom. */
function layout(nodes: GraphNode[], edges: GraphEdge[], center: number) {
  const sim: SimNode[] = nodes.map((n) => ({ ...n, r: radius(n.lines), ...(n.id === center ? { fx: 0, fy: 0 } : {}) }));
  const byId = new Map(sim.map((n) => [n.id, n]));
  const links = edges
    .filter((e) => byId.has(e.source) && byId.has(e.target))
    .map((e) => ({ id: e.id, source: e.source, target: e.target, edge: e }));
  const s = forceSimulation(sim)
    .force("link", forceLink<SimNode, (typeof links)[number]>(links).id((d) => d.id).distance((l) => 60 + Math.min(80, (l.source as unknown as SimNode).r + (l.target as unknown as SimNode).r) * 1.4).strength(0.5))
    .force("charge", forceManyBody().strength(-340))
    .force("x", forceX(0).strength(0.04))
    .force("y", forceY(0).strength(0.06))
    .force("collide", forceCollide<SimNode>((d) => d.r + 14))
    .stop();
  for (let i = 0; i < 320; i++) s.tick();
  const xs = sim.map((n) => n.x ?? 0);
  const ys = sim.map((n) => n.y ?? 0);
  const pad = 60;
  const box = {
    x: Math.min(...xs) - pad,
    y: Math.min(...ys) - pad,
    w: Math.max(...xs) - Math.min(...xs) + pad * 2,
    h: Math.max(...ys) - Math.min(...ys) + pad * 2,
  };
  return { nodes: sim, links: links as unknown as SimLink[], box };
}

export function GraphCanvas({
  nodes,
  edges,
  center,
  selectedNode,
  selectedEdge,
  onSelectNode,
  onSelectEdge,
}: {
  nodes: GraphNode[];
  edges: GraphEdge[];
  center: number;
  selectedNode: number | null;
  selectedEdge: number | null;
  onSelectNode: (id: number) => void;
  onSelectEdge: (id: number) => void;
}) {
  const { nodes: sim, links, box } = useMemo(() => layout(nodes, edges, center), [nodes, edges, center]);
  const [view, setView] = useState({ k: 1, x: 0, y: 0 });
  const [hover, setHover] = useState<number | null>(null);
  const drag = useRef<{ x: number; y: number; vx: number; vy: number; moved: boolean } | null>(null);
  const svgRef = useRef<SVGSVGElement>(null);

  const focus = hover ?? (selectedNode !== center ? selectedNode : null);
  const neighbours = useMemo(() => {
    if (focus == null) return null;
    const s = new Set([focus]);
    for (const l of links) {
      if (l.source.id === focus) s.add(l.target.id);
      if (l.target.id === focus) s.add(l.source.id);
    }
    return s;
  }, [focus, links]);

  const zoom = (f: number) => setView((v) => ({ ...v, k: Math.max(0.3, Math.min(4, v.k * f)) }));
  const unitsPerPx = () => {
    const el = svgRef.current;
    if (!el) return 1;
    return Math.max(box.w / el.clientWidth, box.h / el.clientHeight);
  };

  return (
    <div className="relative h-full w-full touch-none select-none">
      <svg
        ref={svgRef}
        role="img"
        aria-label={`Knowledge graph with ${nodes.length} bubbles and ${edges.length} lines. Use Tab to move between bubbles and Enter to open one.`}
        viewBox={`${box.x} ${box.y} ${box.w} ${box.h}`}
        className="h-full w-full cursor-grab active:cursor-grabbing"
        onWheel={(e) => zoom(e.deltaY < 0 ? 1.12 : 1 / 1.12)}
        onPointerDown={(e) => {
          if ((e.target as Element).closest("[data-hit]")) return;
          (e.currentTarget as Element).setPointerCapture(e.pointerId);
          drag.current = { x: e.clientX, y: e.clientY, vx: view.x, vy: view.y, moved: false };
        }}
        onPointerMove={(e) => {
          const d = drag.current;
          if (!d) return;
          const u = unitsPerPx() / view.k;
          d.moved = true;
          setView((v) => ({ ...v, x: d.vx + (e.clientX - d.x) * u, y: d.vy + (e.clientY - d.y) * u }));
        }}
        onPointerUp={() => (drag.current = null)}
      >
        <defs>
          <marker id="arrow" viewBox="0 0 10 10" refX="10" refY="5" markerWidth="5" markerHeight="5" orient="auto-start-reverse">
            <path d="M0,0 L10,5 L0,10 z" fill="currentColor" className="text-muted-foreground" />
          </marker>
        </defs>
        <g transform={`translate(${view.x} ${view.y}) scale(${view.k})`}>
          {links.map((l) => {
            const active = selectedEdge === l.id || (focus != null && (l.source.id === focus || l.target.id === focus));
            const faded = focus != null && !active;
            const dx = (l.target.x ?? 0) - (l.source.x ?? 0);
            const dy = (l.target.y ?? 0) - (l.source.y ?? 0);
            const len = Math.hypot(dx, dy) || 1;
            const x2 = (l.target.x ?? 0) - (dx / len) * (l.target.r + 2);
            const y2 = (l.target.y ?? 0) - (dy / len) * (l.target.r + 2);
            return (
              <g key={l.id}>
                <line
                  x1={l.source.x}
                  y1={l.source.y}
                  x2={x2}
                  y2={y2}
                  markerEnd="url(#arrow)"
                  className={selectedEdge === l.id ? "stroke-primary" : "stroke-muted-foreground"}
                  strokeWidth={selectedEdge === l.id ? 2.5 : active ? 1.6 : 1}
                  strokeOpacity={faded ? 0.12 : active ? 0.9 : 0.4}
                  strokeDasharray={l.edge.predicate === "mentions" || l.edge.predicate === "co_mentioned" ? "3 3" : undefined}
                />
                <line
                  data-hit
                  x1={l.source.x}
                  y1={l.source.y}
                  x2={l.target.x}
                  y2={l.target.y}
                  stroke="transparent"
                  strokeWidth={10}
                  className="cursor-pointer"
                  onClick={() => onSelectEdge(l.id)}
                >
                  <title>{`${l.source.name} — ${predicateLabel(l.edge.predicate)} → ${l.target.name}`}</title>
                </line>
                {active && hover != null && (
                  <text
                    x={((l.source.x ?? 0) + (l.target.x ?? 0)) / 2}
                    y={((l.source.y ?? 0) + (l.target.y ?? 0)) / 2}
                    textAnchor="middle"
                    className="pointer-events-none fill-muted-foreground text-[7px]"
                    style={{ paintOrder: "stroke", stroke: "var(--background)", strokeWidth: 3 }}
                  >
                    {predicateLabel(l.edge.predicate)}
                  </text>
                )}
              </g>
            );
          })}
          {sim.map((n) => {
            const ks = kindStyle(n.kind);
            const isSel = selectedNode === n.id;
            const faded = neighbours != null && !neighbours.has(n.id);
            const showLabel =
              isSel || hover === n.id || n.id === center || n.lines >= 8 || sim.length <= 25 || (hover != null && (neighbours?.has(n.id) ?? false));
            return (
              <g
                key={n.id}
                data-hit
                role="button"
                tabIndex={0}
                aria-label={`${n.name} (${ks.label}, ${n.lines} lines)`}
                aria-pressed={isSel}
                transform={`translate(${n.x} ${n.y})`}
                className="cursor-pointer outline-none focus-visible:[&>circle:first-child]:stroke-ring"
                opacity={faded ? 0.25 : 1}
                onClick={() => onSelectNode(n.id)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" || e.key === " ") {
                    e.preventDefault();
                    onSelectNode(n.id);
                  }
                }}
                onPointerEnter={() => setHover(n.id)}
                onPointerLeave={() => setHover(null)}
                onFocus={() => setHover(n.id)}
                onBlur={() => setHover(null)}
              >
                <circle r={n.r + (isSel ? 4 : 0)} fill="none" strokeWidth={isSel || n.id === center ? 2.5 : 0} className="stroke-primary" />
                <circle r={n.r} fill={ks.color} stroke="var(--background)" strokeWidth={1.5} />
                {showLabel && (
                  <text
                    y={n.r + 11}
                    textAnchor="middle"
                    className="pointer-events-none fill-foreground text-[9px] font-medium"
                    style={{ paintOrder: "stroke", stroke: "var(--background)", strokeWidth: 3 }}
                  >
                    {short(n.name)}
                  </text>
                )}
              </g>
            );
          })}
        </g>
      </svg>
      <div className="absolute right-2 bottom-2 flex flex-col gap-1">
        <Button size="icon-sm" variant="outline" aria-label="Zoom in" onClick={() => zoom(1.25)}>
          <Plus aria-hidden />
        </Button>
        <Button size="icon-sm" variant="outline" aria-label="Zoom out" onClick={() => zoom(0.8)}>
          <Minus aria-hidden />
        </Button>
        <Button size="icon-sm" variant="outline" aria-label="Fit to screen" onClick={() => setView({ k: 1, x: 0, y: 0 })}>
          <Maximize2 aria-hidden />
        </Button>
      </div>
    </div>
  );
}
