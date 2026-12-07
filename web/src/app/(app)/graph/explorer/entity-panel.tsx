"use client";

import Link from "next/link";
import { BookOpen, CalendarDays, ChevronRight, Crosshair, Gauge, Globe2, Layers, Network, ScrollText, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { FactLine } from "@/components/graph/fact-line";
import { groupStyle, GROUPS, type GroupKey } from "@/components/graph/kinds";
import { SeverityBadge } from "@/components/severity-badge";
import type { EntityDetail, GraphEdge } from "@/lib/api/models";
import { AGENT_INFO } from "@/lib/domain/agents";
import type { AgentWork } from "@/lib/domain/graph-scene";
import { fmtSpan, fmtValue } from "@/lib/domain/overview";
import { cn } from "@/lib/utils";

interface Neighbour {
  id: number;
  kind: string;
  name: string;
}

/** The selected bubble: what it is, what it connects to, the quoted evidence and its history. */
export function EntityPanel({
  d,
  loading,
  isCenter,
  onCenter,
  onClose,
  onPick,
  name,
}: {
  d: EntityDetail;
  loading: boolean;
  isCenter: boolean;
  onCenter: () => void;
  onClose?: () => void;
  onPick: (id: number) => void;
  name: (id: number) => string;
}) {
  const st = groupStyle(d.kind);
  const others = d.aliases.filter((a) => a !== d.name);
  const nameOf = (id: number) => d.neighbours.find((n) => n.id === id)?.name ?? name(id);
  const neighbours = d.neighbours.filter((n) => n.id !== d.id);
  const a = d.alert ?? null;
  const title = a ? d.name.split(":")[0] : d.name;
  const markets = neighbours.filter((n) => n.kind === "product").map((n) => n.name);
  const publishers = neighbours.filter((n) => n.kind === "tso" || n.kind === "regulator").map((n) => n.name);
  const day = a?.happened_from?.slice(0, 10);

  return (
    <div className={cn("flex flex-col", loading && "opacity-60")}>
      <PanelHead kind={d.kind as GroupKey} title={title} subtitle={<>{st.singular}{d.country && <> · {d.country}</>}{a && <SeverityBadge severity={a.severity} />}</>} onClose={onClose} />
      <Tabs defaultValue="overview" className="gap-0">
        <PanelTabs tabs={[["overview", "Overview"], ["relations", `Relations (${neighbours.length})`], ["evidence", `Evidence (${d.lines.length})`], ["history", "History"]]} />

        <TabsContent value="overview" className="space-y-4 p-4">
          {(a || d.description) && <p className="text-sm leading-relaxed">{a ? d.name : d.description}</p>}
          {a?.corrected && (
            <p className="rounded-md border border-warning/40 bg-warning/10 px-3 py-2 text-xs">
              A reviewer corrected this alert; the figures below are the corrected version.
            </p>
          )}
          <dl className="space-y-1.5 text-sm">
            {a?.happened_from && <Fact icon={CalendarDays} label="Time" value={fmtSpan(a.happened_from, a.happened_to)} />}
            {a && a.new_value != null && <Fact icon={Gauge} label={a.unit === "MW" ? "Peak imbalance" : "Value"} value={fmtValue(a.new_value, a.unit)} />}
            {markets.length > 0 && <Fact icon={Layers} label="Market" value={markets.join(", ")} />}
            {publishers.length > 0 && <Fact icon={ScrollText} label="Published by" value={publishers.join(", ")} />}
            {d.country && <Fact icon={Globe2} label="Country" value={d.country} />}
            <Fact icon={Network} label="Verified lines" value={String(d.lines.length)} />
          </dl>
          <div className="flex flex-wrap gap-2">
            {!isCenter && (
              <Button size="sm" variant="outline" onClick={onCenter}>
                <Crosshair aria-hidden /> Centre the graph here
              </Button>
            )}
            {d.kind !== "event" && (
              <Button size="sm" variant="outline" asChild>
                <Link href={`/wiki/${d.id}`}>
                  <BookOpen aria-hidden /> Read the wiki page
                </Link>
              </Button>
            )}
            {a && day && (
              <Button size="sm" variant="outline" asChild>
                <Link href={`/overview?day=${day}&alert=${a.id}`}>Open the alert</Link>
              </Button>
            )}
          </div>
          {neighbours.length > 0 && (
            <section>
              <h3 className="mb-1.5 flex items-center gap-1.5 text-sm font-semibold">
                <Network className="size-4 text-brand-strong" aria-hidden /> Connected entities ({neighbours.length})
              </h3>
              <NeighbourList items={neighbours.slice(0, 10)} onPick={onPick} />
              {neighbours.length > 10 && <p className="mt-1 text-xs text-muted-foreground">+{neighbours.length - 10} more under Relations.</p>}
            </section>
          )}
          {others.length > 0 && (
            <section>
              <h3 className="mb-1.5 text-xs font-medium text-muted-foreground">Also known as</h3>
              <div className="flex flex-wrap gap-1">
                {others.map((x) => (
                  <span key={x} className="rounded bg-muted px-1.5 py-0.5 text-xs">
                    {x}
                  </span>
                ))}
              </div>
            </section>
          )}
        </TabsContent>

        <TabsContent value="relations" className="space-y-4 p-4">
          {GROUPS.map((g) => {
            const items = neighbours.filter((n) => groupStyle(n.kind).key === g.key);
            if (!items.length) return null;
            return (
              <section key={g.key}>
                <h3 className="mb-1 text-xs font-semibold tracking-wide text-muted-foreground uppercase">
                  {g.label} ({items.length})
                </h3>
                <NeighbourList items={items} onPick={onPick} />
              </section>
            );
          })}
          {!neighbours.length && <p className="text-sm text-muted-foreground">No verified connections yet.</p>}
        </TabsContent>

        <TabsContent value="evidence" className="p-4">
          <p className="mb-3 text-xs text-muted-foreground">
            Every line quotes an approved source and was checked by code or by the verifier.
            {d.rejected_lines > 0 && ` ${d.rejected_lines} more were refused by the checks and are not shown.`}
          </p>
          <ul className="space-y-3">
            {d.lines.map((e) => (
              <li key={e.id} className="border-t pt-3 first:border-0 first:pt-0">
                <FactLine edge={e} name={nameOf} onPick={onPick} />
              </li>
            ))}
          </ul>
        </TabsContent>

        <TabsContent value="history" className="space-y-3 p-4 text-sm">
          <p>
            <span className="text-muted-foreground">Created by </span>
            {d.created_by ?? "the graph extractor"}
          </p>
          {d.merges.length > 0 ? (
            <section>
              <h3 className="mb-1 text-xs font-medium text-muted-foreground">Merged into this bubble</h3>
              <ul className="space-y-1 text-xs">
                {d.merges.map((m) => (
                  <li key={m.id}>
                    &ldquo;{m.merged}&rdquo; by {m.actor} ({m.method}){m.reason ? `: ${m.reason}` : ""}
                  </li>
                ))}
              </ul>
            </section>
          ) : (
            <p className="text-muted-foreground">No other bubbles were merged into this one.</p>
          )}
          <p className="text-muted-foreground">
            {d.rejected_lines > 0 ? `${d.rejected_lines} proposed line${d.rejected_lines === 1 ? " was" : "s were"} refused by the checks.` : "No proposed line was refused."}{" "}
            <Link href="/graph?tab=rejected" className="text-primary hover:underline">
              Refused lines
            </Link>
          </p>
        </TabsContent>
      </Tabs>
    </div>
  );
}

/** An agent bubble: what the agent did for the lines on screen. */
export function AgentPanel({
  work,
  edges,
  name,
  onPick,
  onClose,
  canOpen,
}: {
  work: AgentWork;
  edges: GraphEdge[];
  name: (id: number) => string;
  onPick: (id: number) => void;
  onClose?: () => void;
  canOpen: boolean;
}) {
  const info = AGENT_INFO[work.agent];
  const ids = new Set(work.edgeIds);
  const lines = edges.filter((e) => ids.has(e.id));
  return (
    <div className="flex flex-col">
      <PanelHead kind="agent" title={info.name} subtitle={<>Agent · {info.llm ? "uses a language model" : "fixed rules, no AI"}</>} onClose={onClose} />
      <div className="space-y-4 p-4">
        <p className="text-sm">{info.does}.</p>
        <p className="rounded-md bg-brand-soft px-3 py-2 text-sm text-brand-strong">In this view it {work.summary}.</p>
        {canOpen && (
          <Button size="sm" variant="outline" asChild>
            <Link href={`/agents?agent=${work.agent}`}>See its activity log</Link>
          </Button>
        )}
        <section>
          <h3 className="mb-2 text-sm font-semibold">
            Its lines here ({lines.length}){lines.length > 20 && <span className="font-normal text-muted-foreground">, first 20</span>}
          </h3>
          <ul className="space-y-3">
            {lines.slice(0, 20).map((e) => (
              <li key={e.id} className="border-t pt-3 first:border-0 first:pt-0">
                <FactLine edge={e} name={name} onPick={onPick} />
              </li>
            ))}
          </ul>
        </section>
      </div>
    </div>
  );
}

function PanelHead({ kind, title, subtitle, onClose }: { kind: GroupKey; title: string; subtitle: React.ReactNode; onClose?: () => void }) {
  const Icon = groupStyle(kind).icon;
  return (
    <div className="flex items-start gap-3 border-b p-4">
      <span className="grid size-11 shrink-0 place-items-center rounded-lg" style={{ background: `color-mix(in oklab, var(--kind-${kind}) 16%, var(--card))` }}>
        <Icon className="size-5" style={{ color: `var(--kind-${kind})` }} aria-hidden />
      </span>
      <div className="min-w-0 flex-1">
        <h2 className="text-base leading-snug font-semibold">{title}</h2>
        <p className="mt-0.5 flex flex-wrap items-center gap-1.5 text-xs text-muted-foreground">{subtitle}</p>
      </div>
      {onClose && (
        <Button size="icon-xs" variant="ghost" aria-label="Back to the centre bubble" onClick={onClose}>
          <X aria-hidden />
        </Button>
      )}
    </div>
  );
}

function PanelTabs({ tabs }: { tabs: [string, string][] }) {
  return (
    <TabsList variant="line" className="h-auto w-full justify-start gap-0 overflow-x-auto border-b px-2">
      {tabs.map(([v, l]) => (
        <TabsTrigger
          key={v}
          value={v}
          className="rounded-none border-0 border-b-2 border-transparent px-2.5 py-2 text-[13px] whitespace-nowrap shadow-none! data-[state=active]:border-primary data-[state=active]:text-brand-strong"
        >
          {l}
        </TabsTrigger>
      ))}
    </TabsList>
  );
}

function Fact({ icon: Icon, label, value }: { icon: React.ComponentType<{ className?: string }>; label: string; value: string }) {
  return (
    <div className="flex items-start gap-2">
      <Icon className="mt-0.5 size-4 shrink-0 text-muted-foreground" />
      <dt className="text-muted-foreground">{label}</dt>
      <dd className="ml-auto text-right font-medium">{value}</dd>
    </div>
  );
}

function NeighbourList({ items, onPick }: { items: Neighbour[]; onPick: (id: number) => void }) {
  return (
    <ul className="divide-y rounded-md border">
      {items.map((n) => {
        const g = groupStyle(n.kind);
        const Icon = g.icon;
        return (
          <li key={n.id}>
            <button type="button" onClick={() => onPick(n.id)} className="flex w-full items-center gap-2 px-2.5 py-1.5 text-left text-sm hover:bg-accent">
              <Icon className="size-4 shrink-0" style={{ color: `var(--kind-${g.key})` }} aria-hidden />
              <span className="min-w-0 flex-1 truncate">{n.name}</span>
              <span className="shrink-0 rounded-full px-2 py-0.5 text-[11px]" style={{ background: `color-mix(in oklab, var(--kind-${g.key}) 14%, var(--card))` }}>
                {g.singular.split(" ")[0]}
              </span>
              <ChevronRight className="size-4 shrink-0 text-muted-foreground" aria-hidden />
            </button>
          </li>
        );
      })}
    </ul>
  );
}
