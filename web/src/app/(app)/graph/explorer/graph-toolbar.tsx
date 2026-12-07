"use client";

import Link from "next/link";
import { usePathname, useSearchParams } from "next/navigation";
import { Loader2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { toggleIn } from "@/lib/list";
import { cn } from "@/lib/utils";
import { EntitySearch, type LocalHit } from "./entity-search";
import { GRAPH_VIEWS, type GraphView } from "./graph-explorer";

/** View switch, search, depth and product filter. View, depth and filter live in the URL. */
export function GraphToolbar({
  view,
  depth,
  products,
  activeProducts,
  pending,
  onNavigate,
  search,
}: {
  view: GraphView;
  depth: number;
  products: string[];
  activeProducts: string[];
  pending: boolean;
  onNavigate: (patch: Record<string, string | null>) => void;
  search: { local: LocalHit[]; onQuery: (q: string) => void; onLocal: (id: number) => void };
}) {
  return (
    <div className="flex flex-col gap-2 lg:flex-row lg:flex-wrap lg:items-center">
      <ViewSwitch view={view} />
      <EntitySearch
        className="lg:w-80"
        onPick={(id) => onNavigate({ entity: String(id) })}
        onQuery={search.onQuery}
        local={search.local}
        onLocal={search.onLocal}
      />
      <div className="flex items-center gap-1 text-sm" role="group" aria-label="Depth">
        <span className="px-1 text-xs text-muted-foreground">Depth</span>
        {[1, 2, 3].map((d) => (
          <Button key={d} size="sm" variant={depth === d ? "default" : "outline"} aria-pressed={depth === d} onClick={() => onNavigate({ depth: String(d) })}>
            {d}
          </Button>
        ))}
      </div>
      {products.length > 0 && (
        <div className="flex flex-wrap items-center gap-1" role="group" aria-label="Market filter">
          <span className="px-1 text-xs text-muted-foreground">Market</span>
          {products.map((p) => {
            const on = activeProducts.includes(p);
            return (
              <button
                key={p}
                type="button"
                aria-pressed={on}
                onClick={() => onNavigate({ products: toggleIn(activeProducts, p).join(",") || null })}
                className={cn("h-7 rounded-full border px-2.5 text-xs", on ? "border-primary bg-primary text-primary-foreground" : "bg-surface hover:bg-accent")}
              >
                {p}
              </button>
            );
          })}
        </div>
      )}
      {pending && <Loader2 className="size-4 animate-spin text-muted-foreground lg:ml-auto" aria-label="Loading" />}
    </div>
  );
}

/** Topic map / Around one / 2D / List. The view lives in the URL; the topic map is the default. */
export function ViewSwitch({ view }: { view: GraphView }) {
  const pathname = usePathname();
  const params = useSearchParams();
  const viewHref = (v: GraphView) => {
    const q = new URLSearchParams(params.toString());
    q.set("view", v);
    return `${pathname}?${q.toString()}`;
  };
  return (
    <nav aria-label="Graph view" className="flex w-fit flex-wrap gap-1 rounded-lg border bg-card p-1 shadow-xs">
        {GRAPH_VIEWS.map((v) => {
          const on = v.key === view;
          const Icon = v.icon;
          return (
            <Link
              key={v.key}
              href={viewHref(v.key)}
              scroll={false}
              aria-current={on ? "page" : undefined}
              className={cn(
                "flex h-8 items-center gap-1.5 rounded-md px-3 text-sm font-medium",
                on ? "bg-primary text-primary-foreground shadow-sm" : "text-muted-foreground hover:bg-accent hover:text-foreground",
              )}
            >
              <Icon className="size-4" aria-hidden /> {v.label}
            </Link>
          );
        })}
      </nav>
  );
}
