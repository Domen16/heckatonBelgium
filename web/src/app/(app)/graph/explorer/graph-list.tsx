"use client";

import { Crosshair } from "lucide-react";
import { Button } from "@/components/ui/button";
import { groupStyle, type GroupKey } from "@/components/graph/kinds";
import { SeverityBadge } from "@/components/severity-badge";
import { predicateLabel } from "@/components/graph/kinds";
import type { Scene } from "@/lib/domain/graph-scene";
import { fmtValue } from "@/lib/domain/overview";
import { cn } from "@/lib/utils";

/** The same graph as text: one table per group, with how each bubble is linked to the centre. */
export function GraphList({
  scene,
  layers,
  matches,
  selected,
  onSelect,
  onCenter,
}: {
  scene: Scene;
  layers: ReadonlySet<GroupKey>;
  matches: ReadonlySet<number> | null;
  selected: number;
  onSelect: (id: number) => void;
  onCenter: (id: number) => void;
}) {
  const how = (id: number) => {
    const link = scene.links.find((l) => (l.source === id && l.target === scene.center.id) || (l.target === id && l.source === scene.center.id));
    if (!link) return "via another bubble";
    if (!link.edges.length) return "made these lines";
    return [...new Set(link.edges.map((e) => (e.source === scene.center.id ? predicateLabel(e.predicate) : `${predicateLabel(e.predicate)} (it → centre)`)))].join(", ");
  };
  const groups = scene.groups.filter((g) => layers.has(g.key));
  return (
    <div className="space-y-5 p-4">
      <p className="text-sm">
        Centred on <span className="font-semibold">{scene.center.name}</span>
      </p>
      {groups.map((g) => {
        const st = groupStyle(g.key);
        const Icon = st.icon;
        const rows = matches ? g.members.filter((m) => matches.has(m.id)) : g.members;
        if (!rows.length) return null;
        return (
          <section key={g.key}>
            <h3 className="mb-1.5 flex items-center gap-1.5 text-sm font-semibold">
              <Icon className="size-4" style={{ color: `var(--kind-${g.key})` }} aria-hidden />
              {st.label} <span className="font-normal text-muted-foreground">({g.total}{g.members.length < g.total && `, the ${g.members.length} most connected`})</span>
            </h3>
            <table className="w-full text-sm">
              <thead className="sr-only">
                <tr>
                  <th>Name</th>
                  <th>Link to the centre</th>
                  <th>Lines</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y rounded-md border">
                {rows.map((n) => (
                  <tr key={n.id} className={cn("hover:bg-accent/60", selected === n.id && "bg-brand-soft")}>
                    <td className="max-w-0 px-2.5 py-1.5">
                      <button type="button" onClick={() => onSelect(n.id)} className="block w-full truncate text-left font-medium hover:underline">
                        {n.name}
                      </button>
                      {n.alert && (
                        <span className="mt-0.5 flex items-center gap-1.5 text-xs text-muted-foreground">
                          <SeverityBadge severity={n.alert.severity} /> {fmtValue(n.alert.new_value, n.alert.unit)}
                        </span>
                      )}
                    </td>
                    <td className="w-1/3 px-2 py-1.5 text-xs text-muted-foreground">{how(n.id)}</td>
                    <td className="w-16 px-2 py-1.5 text-right text-xs text-muted-foreground tabular-nums">{n.lines} lines</td>
                    <td className="w-10 px-1 py-1 text-right">
                      {n.id > 0 && (
                        <Button size="icon-xs" variant="ghost" aria-label={`Centre the graph on ${n.name}`} title="Centre the graph here" onClick={() => onCenter(n.id)}>
                          <Crosshair aria-hidden />
                        </Button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </section>
        );
      })}
      {matches && matches.size === 0 && <p className="text-sm text-muted-foreground">Nothing in this graph matches. The search box also looks everywhere else.</p>}
    </div>
  );
}
