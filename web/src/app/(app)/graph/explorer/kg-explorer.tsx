"use client";

import { useMemo, useState, useTransition } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { BookOpen, Crosshair, FileText, Info, Loader2, SlidersHorizontal, TriangleAlert } from "lucide-react";
import { Button } from "@/components/ui/button";
import { GraphCanvas } from "@/components/graph/graph-canvas";
import { kindStyle } from "@/components/graph/kinds";
import { FactLine } from "@/components/graph/fact-line";
import { ToneBadge, type Tone } from "@/components/tone-badge";
import { DefinitionList } from "@/components/definition-list";
import type { KgEdge, KgPage, KgSubgraph, KgTypes, RelationStatus } from "@/lib/api/kg-models";
import { STATUS_INFO, VIA_DOC_BASE, byHop, displayGroup, filterParams, relationLabel, toCanvas, type ExploreFilters } from "@/lib/domain/kg";
import { fmtDate } from "@/lib/format";
import { getKgPage } from "../actions";
import { EntitySearch } from "./entity-search";
import { KgFilters } from "./kg-filters";

const STATUS_TONE: Record<RelationStatus, Tone> = {
  confirmed: "success",
  verified: "info",
  inferred: "warning",
  unverified: "neutral",
  rejected: "danger",
};
export function StatusBadge({ status }: { status: RelationStatus }) {
  return (
    <ToneBadge tone={STATUS_TONE[status]}>
      <span title={STATUS_INFO[status].help}>{STATUS_INFO[status].label}</span>
    </ToneBadge>
  );
}

/** Explore: filters, the subgraph on a 2D canvas, the evidence of what is selected, and the same nodes as a list. */
export function KgExplorer({
  filters,
  types,
  data,
  centrePage,
}: {
  filters: ExploreFilters;
  types: KgTypes;
  data: KgSubgraph;
  centrePage: KgPage;
}) {
  const router = useRouter();
  const pathname = usePathname();
  const [pending, start] = useTransition();
  const [sel, setSel] = useState<number>(data.centre);
  const [selEdge, setSelEdge] = useState<number | null>(null);
  const [page, setPage] = useState<KgPage | null>(centrePage);
  const [loading, setLoading] = useState(false);
  const [showFilters, setShowFilters] = useState(false);

  const canvas = useMemo(() => toCanvas(data), [data]);
  const byId = useMemo(() => new Map(data.nodes.map((n) => [n.id, n])), [data]);
  const docName = useMemo(() => new Map(data.documents.map((d) => [d.id, d.name])), [data]);
  const name = (id: number) => byId.get(id)?.name ?? docName.get(id) ?? `#${id}`;

  function go(f: ExploreFilters) {
    const q = new URLSearchParams({ tab: "explore" });
    for (const [k, v] of Object.entries(filterParams(f))) if (v) q.set(k, v);
    start(() => router.push(`${pathname}?${q.toString()}`, { scroll: false }));
  }

  async function select(id: number) {
    setSel(id);
    setSelEdge(null);
    if (id === page?.id) return;
    setLoading(true);
    const r = await getKgPage(id);
    setLoading(false);
    setPage(r.ok ? r.data : null);
  }

  const edge = selEdge != null ? canvas.edges.find((e) => e.id === selEdge) : null;
  const inferred = selEdge != null && selEdge < 0 && selEdge > VIA_DOC_BASE ? (data.inferred[-selEdge - 1] ?? null) : null;
  const touching = data.edges.filter((e) => e.source === sel || e.target === sel);
  const viaDocs = data.document_evidence.filter((d) => d.entity === sel || d.from === sel);

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <EntitySearch className="w-full sm:w-80" onPick={(id) => go({ ...filters, entity: id })} placeholder="Explore from… (any language)" />
        <div role="group" aria-label="How far to look" className="flex overflow-hidden rounded-md border">
          {([1, 2, 3] as const).map((h) => (
            <button
              key={h}
              type="button"
              aria-pressed={filters.hops === h}
              onClick={() => go({ ...filters, hops: h })}
              className="px-3 py-1.5 text-sm aria-pressed:bg-primary aria-pressed:text-primary-foreground"
            >
              {h} hop{h > 1 ? "s" : ""}
            </button>
          ))}
        </div>
        <Button size="sm" variant="outline" className="xl:hidden" onClick={() => setShowFilters((s) => !s)} aria-expanded={showFilters}>
          <SlidersHorizontal aria-hidden /> Filters
        </Button>
        <p className="ml-auto text-xs text-muted-foreground tabular-nums" aria-live="polite">
          {pending ? (
            <Loader2 className="inline size-3.5 animate-spin" aria-label="Loading" />
          ) : (
            <>
              {data.nodes.length} entities · {data.edges.length} facts
              {data.inferred.length > 0 && <> · {data.inferred.length} inferred</>}
            </>
          )}
        </p>
      </div>
      {data.truncated && (
        <p className="flex items-center gap-1.5 rounded-md border border-warning/30 bg-warning-soft px-3 py-1.5 text-xs text-warning">
          <TriangleAlert className="size-3.5" aria-hidden /> Showing the {data.nodes.length} best-connected entities only. Narrow the filters or lower the hops to see the rest.
        </p>
      )}

      <div className="grid gap-3 xl:grid-cols-[15rem_minmax(0,1fr)_23rem]">
        <aside className={(showFilters ? "block" : "hidden") + " rounded-xl border bg-card p-4 shadow-xs xl:block"}>
          <KgFilters value={filters} types={types} pending={pending} onApply={go} />
        </aside>

        <div className="relative h-[32rem] overflow-hidden rounded-xl border bg-card shadow-xs xl:h-[44rem]">
          {canvas.nodes.length > 1 ? (
            <GraphCanvas
              nodes={canvas.nodes}
              edges={canvas.edges}
              center={data.centre}
              selectedNode={sel}
              selectedEdge={selEdge}
              onSelectNode={select}
              onSelectEdge={(id) => {
                // a "same document" line: show the entity it leads to, whose panel lists those documents
                if (id != null && id <= VIA_DOC_BASE) {
                  const e = canvas.edges.find((x) => x.id === id);
                  if (e) void select(e.target);
                } else setSelEdge(id);
              }}
            />
          ) : (
            <div className="grid h-full place-items-center p-6 text-center text-sm text-muted-foreground">
              Nothing around {name(data.centre)} with these filters. Widen them, or add hops.
            </div>
          )}
          <p className="absolute bottom-2 left-3 flex items-center gap-3 rounded bg-card/90 px-2 py-1 text-[0.7rem] text-muted-foreground">
            <span>
              <span className="mr-1 inline-block h-0.5 w-5 bg-muted-foreground align-middle" /> confirmed / verified
            </span>
            <span>
              <span className="mr-1 inline-block w-5 border-t border-dashed border-muted-foreground align-middle" /> inferred or mention
            </span>
          </p>
        </div>

        <aside className="space-y-3 rounded-xl border bg-card p-4 shadow-xs" aria-label="Evidence" aria-busy={loading}>
          {edge && selEdge != null ? (
            <EdgePanel edge={edge as KgEdge} inferred={inferred} name={name} onPick={select} />
          ) : (
            <NodePanel
              id={sel}
              node={byId.get(sel)}
              page={page?.id === sel ? page : null}
              loading={loading}
              centre={data.centre}
              touching={touching}
              viaDocs={viaDocs}
              name={name}
              onPick={select}
              onExplore={(id) => go({ ...filters, entity: id })}
            />
          )}
        </aside>
      </div>

      <section aria-labelledby="kg-list-h" className="rounded-xl border bg-card p-4 shadow-xs">
        <h2 id="kg-list-h" className="mb-2 text-sm font-semibold">
          The same entities by distance
        </h2>
        <div className="grid gap-3 md:grid-cols-3">
          {byHop(data.nodes).map(([hop, ns]) => (
            <div key={hop}>
              <p className="mb-1 text-xs font-medium text-muted-foreground">{hop === 0 ? "Centre" : hop === 99 ? "Unlinked" : `${hop} hop${hop > 1 ? "s" : ""}`}</p>
              <ul className="space-y-0.5 text-sm">
                {ns.slice(0, 40).map((n) => (
                  <li key={n.id}>
                    <button type="button" onClick={() => select(n.id)} className="flex w-full items-center gap-2 rounded px-1 text-left hover:bg-muted aria-pressed:bg-muted" aria-pressed={sel === n.id}>
                      <span className="size-2.5 shrink-0 rounded-full" style={{ background: kindStyle(displayGroup(n.type)).color }} aria-hidden />
                      <span className="min-w-0 flex-1 truncate">{n.name}</span>
                      <span className="text-xs text-muted-foreground">{n.type_label}</span>
                    </button>
                  </li>
                ))}
                {ns.length > 40 && <li className="text-xs text-muted-foreground">and {ns.length - 40} more</li>}
              </ul>
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}

function NodePanel({
  id,
  node,
  page,
  loading,
  centre,
  touching,
  viaDocs,
  name,
  onPick,
  onExplore,
}: {
  id: number;
  node?: KgSubgraph["nodes"][number];
  page: KgPage | null;
  loading: boolean;
  centre: number;
  touching: KgEdge[];
  viaDocs: KgSubgraph["document_evidence"];
  name: (id: number) => string;
  onPick: (id: number) => void;
  onExplore: (id: number) => void;
}) {
  const c = page?.classification;
  return (
    <>
      <div>
        <h2 className="text-base font-semibold">{node?.name ?? page?.name ?? name(id)}</h2>
        <p className="text-xs text-muted-foreground">
          {c?.type_label ?? node?.type_label}
          {(c?.country ?? node?.country) && <> · {c?.country ?? node?.country}</>}
          {node?.hop != null && node.hop > 0 && <> · {node.hop} hop{node.hop > 1 ? "s" : ""} from the centre</>}
        </p>
      </div>
      <div className="flex flex-wrap gap-2">
        <Button size="sm" asChild>
          <Link href={`/wiki/${id}`}>
            <BookOpen aria-hidden /> Wiki page
          </Link>
        </Button>
        {id !== centre && (
          <Button size="sm" variant="outline" onClick={() => onExplore(id)}>
            <Crosshair aria-hidden /> Explore from here
          </Button>
        )}
      </div>
      {loading && <p className="text-xs text-muted-foreground">Loading…</p>}
      {page && (
        <>
          <DefinitionList
            items={[
              ["Canonical id", c?.canonical_key ? <code className="text-xs">{c.canonical_key}</code> : null],
              ["Typed by", c?.method ? `${c.method === "review" ? "an approver" : "rules"} (${Math.round(Number(c.confidence ?? 0) * 100)}%)` : "not classified yet"],
              ["Verified facts", String(page.counts.facts)],
              ["Sources", String(page.counts.sources)],
            ]}
          />
          <p className="rounded-md bg-muted px-2.5 py-2 text-xs">
            <span className="font-semibold">Relevance to Elia: </span>
            {page.relevance_to_elia.statement}
          </p>
        </>
      )}
      <div>
        <h3 className="mb-1.5 text-xs font-semibold tracking-wide text-muted-foreground uppercase">Evidence on screen ({touching.length})</h3>
        {touching.length === 0 && viaDocs.length === 0 && <p className="text-xs text-muted-foreground">No line on screen touches it.</p>}
        <ul className="max-h-[22rem] space-y-3 overflow-y-auto pr-1">
          {touching.slice(0, 30).map((e) => (
            <li key={e.id}>
              <div className="mb-1 flex items-center gap-1.5">
                <StatusBadge status={e.status} />
                <span className="text-xs text-muted-foreground">{relationLabel(e.relation_type)}</span>
              </div>
              <FactLine edge={e} name={name} onPick={onPick} />
            </li>
          ))}
          {viaDocs.slice(0, 10).map((d) => (
            <li key={`d${d.from}-${d.entity}`} className="text-xs">
              <p className="flex items-center gap-1.5">
                <FileText className="size-3.5 text-muted-foreground" aria-hidden />
                {name(d.from)} and {name(d.entity)} are named in the same document{d.documents.length > 1 ? "s" : ""}:
              </p>
              <ul className="mt-0.5 ml-5 list-disc">
                {d.documents.slice(0, 4).map((x) => (
                  <li key={x}>
                    <Link href={`/wiki/${x}`} className="text-primary hover:underline">
                      {name(x)}
                    </Link>
                  </li>
                ))}
              </ul>
            </li>
          ))}
        </ul>
      </div>
    </>
  );
}

function EdgePanel({
  edge,
  inferred,
  name,
  onPick,
}: {
  edge: KgEdge;
  inferred: KgSubgraph["inferred"][number] | null;
  name: (id: number) => string;
  onPick: (id: number) => void;
}) {
  if (inferred)
    return (
      <>
        <StatusBadge status="inferred" />
        <p className="text-sm">
          <button type="button" className="font-medium text-primary hover:underline" onClick={() => onPick(inferred.source)}>
            {name(inferred.source)}
          </button>{" "}
          and{" "}
          <button type="button" className="font-medium text-primary hover:underline" onClick={() => onPick(inferred.target)}>
            {name(inferred.target)}
          </button>
        </p>
        <p className="flex gap-1.5 rounded-md bg-warning-soft px-2.5 py-2 text-xs">
          <Info className="mt-0.5 size-3.5 shrink-0" aria-hidden />
          {inferred.note}. {STATUS_INFO.inferred.help} Confidence {Math.round(inferred.confidence * 100)}%.
        </p>
        <ul className="list-disc pl-5 text-xs">
          {inferred.documents.map((d) => (
            <li key={d}>
              <Link href={`/wiki/${d}`} className="text-primary hover:underline">
                {name(d)}
              </Link>
            </li>
          ))}
        </ul>
      </>
    );
  return (
    <>
      <div className="flex items-center gap-1.5">
        <StatusBadge status={edge.status} />
        <span className="text-xs text-muted-foreground">
          {name(edge.reads.subject)} {relationLabel(edge.relation_type)} {name(edge.reads.object)}
        </span>
      </div>
      <FactLine edge={edge} name={name} onPick={onPick} />
      <DefinitionList
        items={[
          ["Happened", edge.happened_at ? fmtDate(edge.happened_at) : null],
          ["Published", edge.published_at ? fmtDate(edge.published_at) : null],
          ["Learned", edge.learned_at ? fmtDate(edge.learned_at) : null],
          ["How sure", `${Math.round(edge.confidence * 100)}%: ${STATUS_INFO[edge.status].help}`],
          ["Checked by", edge.verifier_model],
        ]}
      />
    </>
  );
}
