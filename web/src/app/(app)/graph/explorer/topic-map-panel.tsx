"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import { ArrowRight, BookOpen, Box, ChevronRight, CircleHelp, GitFork, Layers, Loader2, Route, Sparkles, X } from "lucide-react";
import type { GraphMap, GraphPath, MapNode } from "@/lib/api/models";
import { Button } from "@/components/ui/button";
import { FactLine } from "@/components/graph/fact-line";
import { KindDot } from "@/components/graph/kind-dot";
import { groupStyle } from "@/components/graph/kinds";
import { linkLabel, linksOf, matchMap, pathQuestion, type MapCluster } from "@/lib/domain/topic-map";
import { askHref } from "@/lib/areas";
import { MAX_QUESTION_LENGTH } from "../../ask/limits";
import { wikiHref } from "@/lib/wiki-links";
import { fmtDate, fmtShortDate } from "@/lib/format";
import { cn } from "@/lib/utils";

interface Common {
  map: GraphMap;
  byId: Map<number, MapNode>;
  clusters: MapCluster[];
  onSelect: (id: number) => void;
  onCluster: (key: string | null) => void;
}

function PanelHead({ icon: Icon, title, sub, onClose }: { icon: typeof Layers; title: React.ReactNode; sub?: React.ReactNode; onClose?: () => void }) {
  return (
    <div className="flex items-start gap-2 border-b px-4 py-3">
      <Icon className="mt-0.5 size-4 shrink-0 text-primary" aria-hidden />
      <div className="min-w-0 flex-1">
        <h2 className="font-semibold leading-snug">{title}</h2>
        {sub && <p className="text-xs text-muted-foreground">{sub}</p>}
      </div>
      {onClose && (
        <Button size="icon-sm" variant="ghost" aria-label="Close" onClick={onClose}>
          <X aria-hidden />
        </Button>
      )}
    </div>
  );
}

function EntityRow({ n, onSelect, right }: { n: MapNode; onSelect: (id: number) => void; right?: React.ReactNode }) {
  return (
    <button type="button" onClick={() => onSelect(n.id)} className="flex w-full items-center gap-2 rounded px-2 py-1.5 text-left text-sm hover:bg-accent">
      <KindDot kind={n.kind} />
      <span className="min-w-0 flex-1 truncate">{n.name}</span>
      {right ?? <span className="shrink-0 text-xs text-muted-foreground tabular-nums">{n.lines}</span>}
    </button>
  );
}

/** Nothing selected: every subject, biggest first. */
export function TopicsPanel({ map, clusters, onCluster }: Common) {
  return (
    <>
      <PanelHead icon={Layers} title="Subjects" sub={`${map.nodes.length} entities, ${map.links.length} links. ${map.documents_folded} documents are folded into the links as evidence.`} />
      <ul className="p-2">
        {clusters.map((c) => (
          <li key={c.key}>
            <button type="button" onClick={() => onCluster(c.key)} className="flex w-full items-center gap-2 rounded px-2 py-2 text-left hover:bg-accent">
              <span className="min-w-0 flex-1">
                <span className="block truncate text-sm font-medium">{c.name}</span>
                <span className="block truncate text-xs text-muted-foreground">{c.top.map((n) => n.name).join(", ")}</span>
              </span>
              <span className="text-xs text-muted-foreground tabular-nums">{c.count}</span>
              <ChevronRight className="size-4 text-muted-foreground" aria-hidden />
            </button>
          </li>
        ))}
      </ul>
      <p className="border-t px-4 py-3 text-xs text-muted-foreground">
        Solid lines are verified facts; dashed lines join entities named together in at least {map.rules.min_shared_documents} documents. Bubbles between two clusters belong to both subjects.
      </p>
    </>
  );
}

/** One subject: what is inside, the most connected entities, its links to other subjects. */
export function ClusterPanel({ map, byId, clusters, onSelect, onCluster, cluster, canAsk }: Common & { cluster: string; canAsk: boolean }) {
  const c = clusters.find((x) => x.key === cluster);
  const members = useMemo(() => map.nodes.filter((n) => n.topic === cluster).sort((a, b) => b.lines - a.lines), [map, cluster]);
  const outward = useMemo(() => {
    const m = new Map<string, number>();
    for (const l of map.links) {
      const a = byId.get(l.source)?.topic;
      const b = byId.get(l.target)?.topic;
      if (a === cluster && b && b !== cluster) m.set(b, (m.get(b) ?? 0) + 1);
      if (b === cluster && a && a !== cluster) m.set(a, (m.get(a) ?? 0) + 1);
    }
    return [...m].sort((x, y) => y[1] - x[1]);
  }, [map, byId, cluster]);
  if (!c) return null;
  const inferred = members.filter((n) => n.topic_inferred).length;
  return (
    <>
      <PanelHead icon={Layers} title={c.name} sub={`${c.count} entities${c.latest ? ` · latest ${fmtDate(c.latest)}` : ""}`} onClose={() => onCluster(null)} />
      <div className="space-y-4 p-4">
        <div className="flex flex-wrap gap-1.5">
          {c.kinds.map((k) => (
            <span key={k.kind} className="flex items-center gap-1.5 rounded-full border px-2 py-0.5 text-xs">
              <KindDot kind={k.kind} /> {k.count} {groupStyle(k.kind).label.toLowerCase()}
            </span>
          ))}
        </div>
        <div className="flex flex-wrap gap-2">
          {cluster !== "other" && (
            <Button size="sm" variant="outline" asChild>
              <Link href={wikiHref.topic(cluster)}>
                <BookOpen aria-hidden /> Topic page
              </Link>
            </Button>
          )}
          {canAsk && cluster !== "other" && (
            <Button size="sm" variant="outline" asChild>
              <Link href={askHref(`What are the most important recent developments in ${c.name}, and who is involved?`)}>
                <Sparkles aria-hidden /> Ask about this
              </Link>
            </Button>
          )}
        </div>
        {outward.length > 0 && (
          <section>
            <h3 className="mb-1 text-xs font-semibold tracking-wide text-muted-foreground uppercase">Linked subjects</h3>
            <ul className="flex flex-wrap gap-1.5">
              {outward.slice(0, 8).map(([k, n]) => (
                <li key={k}>
                  <button type="button" onClick={() => onCluster(k)} className="rounded-full border px-2 py-0.5 text-xs hover:bg-accent">
                    {clusters.find((x) => x.key === k)?.name ?? k} <span className="text-muted-foreground tabular-nums">{n}</span>
                  </button>
                </li>
              ))}
            </ul>
          </section>
        )}
        <section>
          <h3 className="mb-1 text-xs font-semibold tracking-wide text-muted-foreground uppercase">Entities, most connected first</h3>
          <ul>
            {members.slice(0, 40).map((n) => (
              <li key={n.id}>
                <EntityRow n={n} onSelect={onSelect} />
              </li>
            ))}
          </ul>
          {members.length > 40 && <p className="px-2 text-xs text-muted-foreground">and {members.length - 40} more: search to find them.</p>}
          {inferred > 0 && (
            <p className="mt-2 text-xs text-muted-foreground">
              {inferred} of these have no subject in their own documents; they are placed here because their links point here.
            </p>
          )}
        </section>
      </div>
    </>
  );
}

/** One entity: its subjects, its links (each with "why?"), and "find a connection to…". */
export function EntityMapPanel({
  map,
  byId,
  clusters,
  onSelect,
  onCluster,
  id,
  onWhy,
  onClose,
}: Common & { id: number; onWhy: (a: number, b: number) => void; onClose: () => void }) {
  const n = byId.get(id);
  const links = useMemo(() => linksOf(map, id, byId), [map, id, byId]);
  const [q, setQ] = useState("");
  const hits = useMemo(() => [...matchMap(map, q)].filter((x) => x !== id).slice(0, 8).map((x) => byId.get(x)!), [map, q, id, byId]);
  if (!n) return null;
  const st = groupStyle(n.kind);
  const clusterName = (k: string) => clusters.find((c) => c.key === k)?.name ?? k;
  return (
    <>
      <PanelHead icon={st.icon} title={n.name} sub={[st.singular, n.country, `${n.lines} verified lines`].filter(Boolean).join(" · ")} onClose={onClose} />
      <div className="space-y-4 p-4">
        <div className="flex flex-wrap gap-2">
          <Button size="sm" variant="outline" asChild>
            <Link href={wikiHref.entity(n.id)}>
              <BookOpen aria-hidden /> Wiki page
            </Link>
          </Button>
          <Button size="sm" variant="outline" asChild>
            <Link href={`/graph?view=3d&entity=${n.id}`}>
              <Box aria-hidden /> Around this one
            </Link>
          </Button>
        </div>
        <section>
          <h3 className="mb-1 text-xs font-semibold tracking-wide text-muted-foreground uppercase">Subjects</h3>
          <div className="flex flex-wrap gap-1.5">
            <button type="button" onClick={() => onCluster(n.topic)} className="rounded-full border border-primary/50 bg-primary/5 px-2 py-0.5 text-xs hover:bg-accent">
              {clusterName(n.topic)}
              {n.topic_inferred && <span className="text-muted-foreground"> (from its links)</span>}
            </button>
            {n.topics
              .filter((t) => t.key !== n.topic && t.key !== "other")
              .map((t) => (
                <button key={t.key} type="button" onClick={() => onCluster(t.key)} className="rounded-full border px-2 py-0.5 text-xs hover:bg-accent">
                  {clusterName(t.key)} <span className="text-muted-foreground tabular-nums">{t.weight}</span>
                </button>
              ))}
          </div>
        </section>
        <section>
          <h3 className="mb-1 flex items-center gap-1.5 text-xs font-semibold tracking-wide text-muted-foreground uppercase">
            <Route className="size-3.5" aria-hidden /> Find a connection to…
          </h3>
          <input
            type="search"
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder="Type another entity"
            aria-label={`Find how ${n.name} connects to another entity`}
            className="h-8 w-full rounded-md border bg-surface px-2.5 text-sm outline-none focus-visible:ring-2 focus-visible:ring-ring"
          />
          {hits.length > 0 && (
            <ul className="mt-1 rounded-md border">
              {hits.map((h) => (
                <li key={h.id}>
                  <EntityRow n={h} onSelect={() => (setQ(""), onWhy(id, h.id))} right={<ArrowRight className="size-3.5 text-muted-foreground" aria-hidden />} />
                </li>
              ))}
            </ul>
          )}
        </section>
        <section>
          <h3 className="mb-1 text-xs font-semibold tracking-wide text-muted-foreground uppercase">Linked to ({links.length})</h3>
          {links.length ? (
            <ul className="divide-y rounded-md border">
              {links.slice(0, 60).map(({ link, other }) => (
                <li key={other.id} className="flex items-center gap-2 px-2 py-1.5 text-sm">
                  <button type="button" onClick={() => onSelect(other.id)} className="flex min-w-0 flex-1 items-center gap-2 text-left hover:text-primary">
                    <KindDot kind={other.kind} />
                    <span className="min-w-0 flex-1">
                      <span className="block truncate">{other.name}</span>
                      <span className={cn("block truncate text-xs text-muted-foreground", link.kind === "shared_documents" && "italic")}>{linkLabel(link)}</span>
                    </span>
                  </button>
                  <Button size="xs" variant="outline" onClick={() => onWhy(id, other.id)} title={`Why ${n.name} and ${other.name} are connected`}>
                    <CircleHelp aria-hidden /> Why?
                  </Button>
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-sm text-muted-foreground">No links on the map.</p>
          )}
        </section>
      </div>
    </>
  );
}

/** Why two entities are connected: the chain, then every verified step in date order, then "Explain with AI". */
export function PathPanel({ path, pending, error, canAsk, onSelect, onClose }: { path: GraphPath | null; pending: boolean; error: string | null; canAsk: boolean; onSelect: (id: number) => void; onClose: () => void }) {
  const names = useMemo(() => {
    const m = new Map<number, string>();
    path?.nodes.forEach((n) => m.set(n.id, n.name));
    path?.timeline.forEach((e) => (m.set(e.source, e.subject), m.set(e.target, e.object)));
    return m;
  }, [path]);
  return (
    <>
      <PanelHead
        icon={GitFork}
        title={path ? `${path.from.name} and ${path.to.name}` : "Why are they connected?"}
        sub={path?.found ? `${path.nodes.length - 1} step${path.nodes.length === 2 ? "" : "s"} · ${path.timeline.length} verified events, oldest first` : undefined}
        onClose={onClose}
      />
      <div className="space-y-4 p-4">
        {pending && (
          <p className="flex items-center gap-2 text-sm text-muted-foreground">
            <Loader2 className="size-4 animate-spin" aria-hidden /> Tracing the verified facts…
          </p>
        )}
        {error && <p className="text-sm text-danger">{error}</p>}
        {path && !path.found && <p className="text-sm text-muted-foreground">No chain of verified facts joins these two within four steps.</p>}
        {path?.found && (
          <>
            <ol className="flex flex-wrap items-center gap-1 text-sm" aria-label="The chain">
              {path.nodes.map((n, i) => (
                <li key={n.id} className="flex items-center gap-1">
                  {i > 0 && <ArrowRight className="size-3.5 text-muted-foreground" aria-hidden />}
                  <button type="button" onClick={() => onSelect(n.id)} className="flex items-center gap-1.5 rounded-full border px-2 py-0.5 hover:bg-accent">
                    <KindDot kind={n.kind} />
                    <span className="max-w-40 truncate">{n.name}</span>
                  </button>
                </li>
              ))}
            </ol>
            {canAsk && (
              <div className="rounded-lg border border-primary/30 bg-primary/5 p-3 text-sm">
                <Button size="sm" asChild>
                  <Link href={askHref(pathQuestion(path, MAX_QUESTION_LENGTH))}>
                    <Sparkles aria-hidden /> Explain with AI
                  </Link>
                </Button>
                <p className="mt-1.5 text-xs text-muted-foreground">Opens Ask with these facts filled in. Nothing is sent until you press Ask; every sentence of the answer is checked against its source.</p>
              </div>
            )}
            <ol className="relative space-y-4 border-l pl-4">
              {path.timeline.map((e) => {
                const when = e.happened_at ?? e.published_at;
                return (
                  <li key={e.id} className="relative">
                    <span className="absolute top-1.5 -left-[21px] size-2.5 rounded-full border-2 border-card bg-primary" aria-hidden />
                    <p className="mb-0.5 text-xs font-medium text-muted-foreground tabular-nums">{when ? fmtShortDate(when) + " " + when.slice(0, 4) : "date not stated"}</p>
                    <FactLine edge={e} name={(x) => names.get(x) ?? String(x)} onPick={onSelect} />
                  </li>
                );
              })}
            </ol>
          </>
        )}
      </div>
    </>
  );
}
