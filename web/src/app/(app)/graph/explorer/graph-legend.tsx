"use client";

import { Checkbox } from "@/components/ui/checkbox";
import { GROUPS, type GroupKey } from "@/components/graph/kinds";
import type { Scene } from "@/lib/domain/graph-scene";

/** Legend (colour and line style) and the layer switches, one per group present in the graph. */
export function GraphLegend({
  scene,
  layers,
  onLayers,
  nodes,
  edges,
  matches,
}: {
  scene: Scene;
  layers: ReadonlySet<GroupKey>;
  onLayers: (l: ReadonlySet<GroupKey>) => void;
  nodes: number;
  edges: number;
  /** matches of the current search, null when not searching */
  matches: number | null;
}) {
  const present = GROUPS.filter((g) => g.key === scene.center.kind || scene.groups.some((x) => x.key === g.key));
  const toggle = (k: GroupKey, on: boolean) => {
    const next = new Set(layers);
    if (on) next.add(k);
    else next.delete(k);
    onLayers(next);
  };
  return (
    <div className="flex flex-col gap-2 border-t px-3 py-2 text-xs lg:flex-row lg:items-center lg:gap-4">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <span className="font-semibold">Legend</span>
        <span className="flex items-center gap-1.5 text-muted-foreground">
          <svg width="22" height="6" aria-hidden>
            <line x1="0" y1="3" x2="22" y2="3" stroke="var(--primary)" strokeWidth="2" />
          </svg>
          Line to the centre
        </span>
        <span className="flex items-center gap-1.5 text-muted-foreground">
          <svg width="22" height="6" aria-hidden>
            <line x1="0" y1="3" x2="22" y2="3" stroke="currentColor" strokeWidth="1.5" strokeDasharray="4 3" />
          </svg>
          Other line / agent
        </span>
      </div>
      <fieldset className="flex flex-wrap items-center gap-x-3 gap-y-1.5 lg:ml-auto">
        <legend className="sr-only">Layers</legend>
        <span className="font-semibold" aria-hidden>
          Layers
        </span>
        {present.map((g) => {
          const on = layers.has(g.key);
          const isCenter = g.key === scene.center.kind && !scene.groups.some((x) => x.key === g.key);
          return (
            <label key={g.key} className="flex cursor-pointer items-center gap-1.5">
              <Checkbox checked={on || isCenter} disabled={isCenter} onCheckedChange={(v) => toggle(g.key, v === true)} />
              <span className="size-2.5 rounded-full" style={{ background: `var(--kind-${g.key})` }} aria-hidden />
              {g.label}
            </label>
          );
        })}
        <span className="text-muted-foreground lg:ml-2">
          {matches != null ? `${matches} match${matches === 1 ? "" : "es"} · ` : ""}
          {nodes} bubbles · {edges} verified lines
        </span>
      </fieldset>
    </div>
  );
}
