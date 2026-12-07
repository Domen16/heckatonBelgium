"use client";

import { useState } from "react";
import Link from "next/link";
import {
  CalendarDays, Check, ChevronDown, CircleAlert, Clock, ExternalLink, FileText, Gauge, Hash, MapPin, Network, ShieldCheck, TrendingUp, User, X,
  type LucideIcon,
} from "lucide-react";
import type { ChangePanel } from "@/lib/api/models";
import { alertTitle, fmtNumber, fmtSpan, fmtUnit, fmtValue } from "@/lib/domain/overview";
import { fmtDate, fmtDateTime } from "@/lib/format";
import { SeverityBadge } from "@/components/severity-badge";
import { cn } from "@/lib/utils";

type Tab = "overview" | "evidence" | "validation" | "related";

const STAT_ICON: Record<string, LucideIcon> = { flagged: Hash, above: TrendingUp, max: Gauge, min: Gauge, peak: Gauge };

function Section({ icon: Icon, title, children, collapsible = false }: { icon: LucideIcon; title: React.ReactNode; children: React.ReactNode; collapsible?: boolean }) {
  const [open, setOpen] = useState(true);
  const head = (
    <>
      <Icon className="size-4 text-primary" aria-hidden />
      <span className="flex-1 text-left font-semibold">{title}</span>
      {collapsible && <ChevronDown className={cn("size-4 text-muted-foreground transition-transform", open && "rotate-180")} aria-hidden />}
    </>
  );
  return (
    <section className="rounded-lg border bg-card">
      {collapsible ? (
        <button type="button" onClick={() => setOpen((o) => !o)} aria-expanded={open} className="flex w-full items-center gap-2 px-3 py-2.5 text-sm">
          {head}
        </button>
      ) : (
        <h3 className="flex items-center gap-2 px-3 pt-2.5 text-sm">{head}</h3>
      )}
      {open && <div className={cn("px-3 pb-3", !collapsible && "pt-2")}>{children}</div>}
    </section>
  );
}

function sourceLabel(s: ChangePanel["sources"][number], c: ChangePanel) {
  if (s.title) return `${s.publisher} – ${s.title}`;
  if (c.subject === "BE imbalance") return `${s.publisher} – Imbalance prices (${fmtSpan(c.happened_from, c.happened_to).replace(/^\d{2} \w{3}, /, "")})`;
  return s.publisher;
}

function Evidence({ c }: { c: ChangePanel }) {
  if (!c.sources.length) return <p className="text-sm text-muted-foreground">No source documents.</p>;
  return (
    <ul className="space-y-2">
      {c.sources.map((s) => (
        <li key={s.id} className="flex items-center gap-2.5">
          <span className="flex size-8 shrink-0 items-center justify-center rounded-md bg-muted">
            <FileText className="size-4 text-muted-foreground" aria-hidden />
          </span>
          <span className="min-w-0 flex-1">
            <span className="block truncate text-sm font-medium">{sourceLabel(s, c)}</span>
            <span className="block text-xs text-muted-foreground">
              {s.publisher === "Elia" ? "Open data platform" : "Approved source"} · {fmtDate(s.published_at ?? s.fetched_at)}
            </span>
          </span>
          <span className="flex shrink-0 items-center gap-1 rounded-full border border-success/30 bg-success-soft px-2 py-0.5 text-xs font-medium text-success" title="From a source approved in the registry (four-eyes)">
            <Check className="size-3" aria-hidden /> Approved
          </span>
          {s.url && (
            <a href={s.url} target="_blank" rel="noreferrer" className="shrink-0 text-muted-foreground hover:text-foreground" aria-label={`Open ${s.publisher} source`}>
              <ExternalLink className="size-4" aria-hidden />
            </a>
          )}
        </li>
      ))}
    </ul>
  );
}

function Trail({ c }: { c: ChangePanel }) {
  return (
    <ol className="relative ml-1">
      {c.trail.map((t, i) => {
        const human = t.step.startsWith("Human");
        return (
          <li key={i} className="relative flex gap-3 pb-3 last:pb-0">
            {i < c.trail.length - 1 && <span className="absolute top-5 bottom-0 left-[9px] w-0.5 bg-primary/40" aria-hidden />}
            <span
              className={cn(
                "relative z-[1] flex size-5 shrink-0 items-center justify-center rounded-full",
                human ? "border-2 border-primary bg-card" : "bg-primary text-primary-foreground",
              )}
              aria-hidden
            >
              {!human && <Check className="size-3" strokeWidth={3} />}
            </span>
            <div className="min-w-0 flex-1">
              <p className="flex flex-wrap items-center gap-x-3 text-sm font-medium">
                {t.step}
                {t.by && (
                  <span className="flex items-center gap-1 text-xs font-normal text-muted-foreground">
                    <User className="size-3.5" aria-hidden /> {t.by}
                  </span>
                )}
              </p>
              <p className="text-xs text-muted-foreground">{fmtDateTime(t.at)}</p>
              {t.detail && human && <p className="mt-0.5 text-xs text-muted-foreground">{t.detail}</p>}
            </div>
          </li>
        );
      })}
    </ol>
  );
}

function Related({ c, alertHref }: { c: ChangePanel; alertHref: string }) {
  return (
    <div className="space-y-3">
      {c.graph_entity != null && (
        <Link
          href={`/graph?entity=${c.graph_entity}&depth=2`}
          className="flex items-center gap-2 rounded-lg border bg-brand-soft px-3 py-2 text-sm font-medium text-brand-strong hover:underline"
        >
          <Network className="size-4" aria-hidden /> Explore this alert in the knowledge graph
        </Link>
      )}
      {c.related.length > 0 ? (
        <ul className="divide-y rounded-lg border bg-card">
          {c.related.map((r) => (
            <li key={r.id}>
              <Link href={alertHref.replace("{id}", String(r.id))} scroll={false} className="flex items-center gap-2.5 px-3 py-2 hover:bg-muted/60">
                <SeverityBadge severity={r.severity} />
                <span className="min-w-0 flex-1">
                  <span className="block truncate text-sm font-medium">{alertTitle(r)}</span>
                  <span className="block text-xs text-muted-foreground">{fmtSpan(r.happened_from, r.happened_to)}</span>
                </span>
                <span className="text-xs font-semibold whitespace-nowrap text-brand-strong">{fmtValue(r.new_value, r.unit)}</span>
              </Link>
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-sm text-muted-foreground">No related alerts within a day of this one.</p>
      )}
      {c.entities.length > 0 && (
        <div>
          <p className="mb-1.5 text-xs font-medium text-muted-foreground">In the knowledge graph</p>
          <ul className="flex flex-wrap gap-1.5">
            {c.entities.map((e) => (
              <li key={e.id} className="rounded-full border bg-card px-2.5 py-0.5 text-xs">
                {e.name}
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}

/** Published values from the same quarter-hour, outages active then, other alerts that day. Context, not a cause. */
function SameTime({ c, alertHref }: { c: ChangePanel; alertHref: string }) {
  const x = c.context;
  if (!x || (!x.values.length && !x.outages.length && !x.alerts.length)) {
    return <p className="text-sm text-muted-foreground">No other published values for this moment.</p>;
  }
  return (
    <div className="space-y-3 text-sm">
      {x.values.length > 0 && (
        <dl className="divide-y rounded-lg border">
          {x.values.map((v) => (
            <div key={v.predicate} className="flex items-baseline gap-2 px-2.5 py-1.5">
              <dt className="min-w-0 flex-1 truncate text-muted-foreground" title={v.label}>{v.label}</dt>
              <dd className="font-semibold tabular-nums" title={`claim ${v.claim_id}, source ${v.source_id}`}>
                {fmtNumber(v.value)} <span className="text-xs font-normal">{fmtUnit(v.unit)}</span>
              </dd>
            </div>
          ))}
        </dl>
      )}
      {x.outages.length > 0 && (
        <div>
          <p className="mb-1 text-xs font-medium text-muted-foreground">Outages active then (BE, FR, NL)</p>
          <ul className="space-y-0.5">
            {x.outages.map((o) => (
              <li key={o.id} className="flex gap-2">
                <span className="min-w-0 flex-1 truncate">
                  {o.asset_name} <span className="text-muted-foreground">({o.bidding_zone}{o.fuel ? `, ${o.fuel}` : ""}, {o.planned ? "planned" : "forced"})</span>
                </span>
                <span className="tabular-nums">{o.unavailable_mw != null ? `${fmtNumber(o.unavailable_mw)} MW` : ""}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
      {x.alerts.length > 0 && (
        <div>
          <p className="mb-1 text-xs font-medium text-muted-foreground">Other alerts that day</p>
          <ul className="space-y-1">
            {x.alerts.map((a) => (
              <li key={a.id}>
                <Link href={alertHref.replace("{id}", String(a.id))} scroll={false} className="flex items-center gap-2 hover:underline">
                  <SeverityBadge severity={a.severity} />
                  <span className="min-w-0 flex-1 truncate">{a.title ?? a.summary}</span>
                </Link>
              </li>
            ))}
          </ul>
        </div>
      )}
      <p className="text-xs text-muted-foreground">{x.note}</p>
    </div>
  );
}

/** The selected alert: what happened, the numbers behind it, its sources and every step it went through. */
export function AlertPanel({ c, closeHref, alertHref, region }: { c: ChangePanel; closeHref: string; alertHref: string; region: string }) {
  const [tab, setTab] = useState<Tab>("overview");
  const tabs: { key: Tab; label: string }[] = [
    { key: "overview", label: "Overview" },
    { key: "evidence", label: `Evidence (${c.sources.length})` },
    { key: "validation", label: "Validation" },
    { key: "related", label: "Related" },
  ];
  const firstUrl = c.sources.find((s) => s.url)?.url;
  return (
    <aside aria-label="Alert details" className="rounded-xl border bg-card p-4 shadow-xs lg:sticky lg:top-20">
      <div className="flex items-start gap-2">
        <SeverityBadge severity={c.severity} className="mt-1" />
        <h2 className="min-w-0 flex-1 text-lg leading-snug font-semibold">
          {alertTitle(c)}
          {firstUrl && (
            <a href={firstUrl} target="_blank" rel="noreferrer" className="ml-1.5 inline-block align-middle text-muted-foreground hover:text-foreground" aria-label="Open the source">
              <ExternalLink className="size-4" aria-hidden />
            </a>
          )}
        </h2>
        <Link href={closeHref} scroll={false} className="rounded p-0.5 text-muted-foreground hover:bg-muted hover:text-foreground" aria-label="Close alert details">
          <X className="size-5" aria-hidden />
        </Link>
      </div>
      {c.new_value != null && (
        <p className="mt-1 text-2xl font-bold text-brand-strong tabular-nums">
          {c.unit === "EUR" ? fmtValue(c.new_value, c.unit) : `${fmtNumber(c.new_value)} ${fmtUnit(c.unit)}`}
        </p>
      )}
      <p className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-sm text-muted-foreground">
        <span className="flex items-center gap-1.5">
          <CalendarDays className="size-4" aria-hidden /> {fmtSpan(c.happened_from, c.happened_to)}
        </span>
        <span className="h-4 w-px bg-border" aria-hidden />
        <span className="flex items-center gap-1.5">
          <MapPin className="size-4" aria-hidden /> {c.regions[0] === "BE" || !c.regions.length ? region : c.regions.join(", ")}
        </span>
      </p>

      <div role="tablist" aria-label="Alert details" className="mt-3 grid grid-cols-4 border-b text-sm">
        {tabs.map((t) => (
          <button
            key={t.key}
            role="tab"
            type="button"
            aria-selected={tab === t.key}
            onClick={() => setTab(t.key)}
            className={cn(
              "-mb-px border-b-2 px-1 py-2 whitespace-nowrap transition-colors",
              tab === t.key ? "border-primary font-semibold text-brand-strong" : "border-transparent text-muted-foreground hover:text-foreground",
            )}
          >
            {t.label}
          </button>
        ))}
      </div>

      <div className="mt-3 space-y-3" role="tabpanel">
        {tab === "overview" && (
          <>
            <Section icon={FileText} title="Summary">
              <p className="text-sm leading-relaxed">{c.summary}</p>
              {c.correction_reason && (
                <p className="mt-2.5 flex gap-2 rounded-md border border-warning/30 bg-warning-soft px-2.5 py-2 text-xs text-foreground">
                  <CircleAlert className="mt-px size-4 shrink-0 text-warning" aria-hidden />
                  <span>
                    <span className="font-semibold">Corrected alert.</span> {c.correction_reason}
                  </span>
                </p>
              )}
            </Section>
            {c.stats.length > 0 && (
              <div className={cn("grid gap-2", c.stats.length === 3 ? "grid-cols-3" : "grid-cols-2")}>
                {c.stats.map((s) => {
                  const Icon = STAT_ICON[s.key] ?? Hash;
                  return (
                    <div key={s.key} className="rounded-lg border bg-card p-2.5" title={s.hint ?? undefined}>
                      <p className="flex items-center gap-1 text-[0.7rem] leading-tight text-muted-foreground">
                        <Icon className="size-3.5 shrink-0 text-primary" aria-hidden /> {s.label}
                      </p>
                      <p className="mt-1 text-lg font-bold tabular-nums">
                        {fmtNumber(s.value)} {s.unit && <span className="text-xs font-semibold">{s.unit}</span>}
                      </p>
                    </div>
                  );
                })}
              </div>
            )}
            {c.context && (
              <Section icon={Clock} title={`At the same time${c.context.at ? ` (${fmtDateTime(c.context.at)})` : ""}: context, not a cause`} collapsible>
                <SameTime c={c} alertHref={alertHref} />
              </Section>
            )}
            <Section icon={FileText} title={`Supporting evidence (${c.sources.length})`} collapsible>
              <Evidence c={c} />
            </Section>
            <Section icon={ShieldCheck} title="Validation trail" collapsible>
              <Trail c={c} />
            </Section>
          </>
        )}
        {tab === "evidence" && <Evidence c={c} />}
        {tab === "validation" && <Trail c={c} />}
        {tab === "related" && <Related c={c} alertHref={alertHref} />}
      </div>
    </aside>
  );
}
