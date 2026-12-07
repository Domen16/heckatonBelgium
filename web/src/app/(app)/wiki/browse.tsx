import Link from "next/link";
import { Library } from "lucide-react";
import { api, toResult, unwrap } from "@/lib/api/server";
import type { ConsultationRow, DocumentRow, EntitySummary, MarketSeries, SearchResult, SearchType, Severity, SourceRow, TopicRow } from "@/lib/api/models";
import { ErrorPanel } from "@/components/error-panel";
import { EmptyState } from "@/components/empty-state";
import { PillTabs, hrefWith } from "@/components/pill-tabs";
import { SeverityBadge } from "@/components/severity-badge";
import { StatusBadge } from "@/components/status-badge";
import { GROUPS, groupStyle } from "@/components/graph/kinds";
import { Highlight } from "@/components/wiki/highlight";
import { TypeIcon } from "@/components/wiki/type-icon";
import { hitHref, TYPE_LABEL, wikiHref } from "@/lib/wiki-links";
import { fmtDate } from "@/lib/format";

/** A card that links to a wiki page: title, optional right-hand note, one or two lines under it. */
function Card({ href, title, note, children }: { href: string; title: React.ReactNode; note?: React.ReactNode; children?: React.ReactNode }) {
  return (
    <li>
      <Link
        href={href}
        className="flex h-full flex-col rounded-lg border bg-card p-3 shadow-xs transition-colors hover:border-primary/50 hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
      >
        <span className="flex items-baseline gap-2">
          <span className="min-w-0 flex-1 truncate font-medium">{title}</span>
          {note && <span className="shrink-0 text-xs text-muted-foreground tabular-nums">{note}</span>}
        </span>
        {children && <span className="mt-1 line-clamp-2 text-xs text-muted-foreground">{children}</span>}
      </Link>
    </li>
  );
}

const Grid = ({ children }: { children: React.ReactNode }) => <ul className="grid gap-2 sm:grid-cols-2 xl:grid-cols-3">{children}</ul>;
const plural = (n: number, w: string) => `${n} ${w}${n === 1 ? "" : "s"}`;

export async function BrowseEntities({ kind }: { kind?: string }) {
  const r = await toResult(() => unwrap<EntitySummary[]>(api().GET("/graph/entities", { params: { query: { limit: 500 } } })));
  if (!r.ok) return <ErrorPanel title="Could not load entities" message={r.message} />;
  const all = r.data.filter((e) => e.kind !== "document");
  const groups = GROUPS.filter((g) => g.key !== "agent" && g.key !== "document")
    .map((g) => ({ ...g, items: all.filter((e) => groupStyle(e.kind).key === g.key) }))
    .filter((g) => g.items.length)
    .sort((a, b) => Number(a.key === "event") - Number(b.key === "event"));
  const shown = kind ? groups.filter((g) => g.key === kind) : groups;
  return (
    <>
      <PillTabs
        label="Filter by kind"
        className="mb-5"
        tabs={[
          { href: "/wiki", label: "All", count: all.length, active: !kind },
          ...groups.map((g) => ({ href: hrefWith("/wiki", {}, { kind: g.key }), label: g.label, count: g.items.length, active: kind === g.key })),
        ]}
      />
      <div className="space-y-6">
        {shown.map((g) => {
          const Icon = g.icon;
          return (
            <section key={g.key} aria-labelledby={`wiki-${g.key}`}>
              <h2 id={`wiki-${g.key}`} className="mb-2 flex items-center gap-2 text-sm font-semibold">
                <Icon className="size-4" style={{ color: `var(--kind-${g.key})` }} aria-hidden /> {g.label}
                <span className="font-normal text-muted-foreground">{g.items.length}</span>
              </h2>
              <Grid>
                {g.items.map((e) => (
                  <Card key={e.id} href={wikiHref.entity(e.id)} title={e.name} note={plural(e.lines, "fact")}>
                    {[e.country, e.description].filter(Boolean).join(" · ")}
                  </Card>
                ))}
              </Grid>
            </section>
          );
        })}
      </div>
    </>
  );
}

export async function BrowseTopics() {
  const r = await toResult(() => unwrap<TopicRow[]>(api().GET("/topics")));
  if (!r.ok) return <ErrorPanel title="Could not load topics" message={r.message} />;
  const roots = r.data.filter((t) => !t.parent);
  return (
    <div className="space-y-5">
      {roots.map((t) => {
        const kids = r.data.filter((k) => k.parent === t.key);
        return (
          <section key={t.key}>
            <Grid>
              <Card href={wikiHref.topic(t.key)} title={t.name} note={`${plural(t.documents, "doc")} · ${plural(t.events, "event")}`}>
                {t.description}
              </Card>
              {kids.map((k) => (
                <Card key={k.key} href={wikiHref.topic(k.key)} title={<span className="text-muted-foreground">{t.name} › <span className="text-foreground">{k.name}</span></span>} note={plural(k.documents, "doc")}>
                  {k.description}
                </Card>
              ))}
            </Grid>
          </section>
        );
      })}
    </div>
  );
}

const PROVIDER_LABEL: Record<string, string> = {
  gridintel: "Grid Intel (Elia, Energy-Charts, regelleistung.net)",
  jao: "JAO (cross-border capacity, Core flow-based)",
  elia: "Elia",
  entsoe: "ENTSO-E",
  worldbank: "World Bank",
  elexon: "Elexon",
  openmeteo: "Open-Meteo",
};

export async function BrowseMarkets() {
  const r = await toResult(() => unwrap<MarketSeries[]>(api().GET("/markets")));
  if (!r.ok) return <ErrorPanel title="Could not load market series" message={r.message} />;
  const providers = [...new Set(r.data.map((m) => m.provider))];
  return (
    <div className="space-y-6">
      {providers.map((p) => {
        const items = r.data.filter((m) => m.provider === p);
        return (
          <section key={p}>
            <h2 className="mb-2 text-sm font-semibold">
              {PROVIDER_LABEL[p] ?? p} <span className="font-normal text-muted-foreground">{items.length}</span>
            </h2>
            <Grid>
              {items.map((m) => (
                <Card key={m.key} href={wikiHref.series(m.key)} title={m.name} note={m.status === "active" ? (m.flags_30d ? plural(m.flags_30d, "flag") : m.unit) : m.status.replace(/_/g, " ")}>
                  {m.description}
                </Card>
              ))}
            </Grid>
          </section>
        );
      })}
    </div>
  );
}

export async function BrowseSources() {
  const r = await toResult(() => unwrap<SourceRow[]>(api().GET("/sources")));
  if (!r.ok) return <ErrorPanel title="Could not load sources" message={r.message} />;
  return (
    <Grid>
      {r.data.map((s) => (
        <Card key={s.id} href={wikiHref.source(s.id)} title={s.name} note={<StatusBadge status={s.status} />}>
          {s.publisher} · {s.type} · {s.schedule}
        </Card>
      ))}
    </Grid>
  );
}

export async function BrowseDocuments() {
  const r = await toResult(() => unwrap<DocumentRow[]>(api().GET("/documents", { params: { query: { limit: 150 } } })));
  if (!r.ok) return <ErrorPanel title="Could not load documents" message={r.message} />;
  return (
    <>
      <p className="mb-3 text-xs text-muted-foreground">The newest {r.data.length}. Search finds any document by the words in its text.</p>
      <ul className="divide-y rounded-lg border bg-card shadow-xs">
        {r.data.map((d) => (
          <li key={d.id}>
            <Link href={wikiHref.document(d.id)} className="flex items-baseline gap-3 px-3 py-2 text-sm hover:bg-accent">
              <span className="w-24 shrink-0 text-xs text-muted-foreground tabular-nums">{fmtDate(d.published_at ?? d.fetched_at)}</span>
              <span className="min-w-0 flex-1 truncate">{d.title ?? d.url}</span>
              <span className="hidden shrink-0 text-xs text-muted-foreground sm:inline">{d.publisher}</span>
            </Link>
          </li>
        ))}
      </ul>
    </>
  );
}

interface ChangeRow {
  id: number;
  rule: string;
  severity: Severity;
  title: string | null;
  summary: string | null;
  happened_from: string | null;
  supersedes: number | null;
}

export async function BrowseAlerts() {
  const r = await toResult(() => unwrap<ChangeRow[]>(api().GET("/changes", { params: { query: { limit: 150 } } })));
  if (!r.ok) return <ErrorPanel title="Could not load alerts" message={r.message} />;
  return (
    <ul className="divide-y rounded-lg border bg-card shadow-xs">
      {r.data.map((c) => (
        <li key={c.id}>
          <Link href={wikiHref.alert(c.id)} className="flex items-center gap-3 px-3 py-2 text-sm hover:bg-accent">
            <span className="w-24 shrink-0 text-xs text-muted-foreground tabular-nums">{fmtDate(c.happened_from)}</span>
            <SeverityBadge severity={c.severity} />
            <span className="min-w-0 flex-1 truncate">{c.title ?? c.summary}</span>
            <span className="hidden shrink-0 text-xs text-muted-foreground sm:inline">{c.rule.replace(/_/g, " ")}</span>
          </Link>
        </li>
      ))}
    </ul>
  );
}

/** Full results for ?q=, grouped by type, with a type filter. */
export async function SearchResults({ q, type }: { q: string; type?: SearchType }) {
  const r = await toResult(() =>
    unwrap<SearchResult>(api().GET("/search", { params: { query: { q, limit: type ? 50 : 8, types: type } } })),
  );
  if (!r.ok) return <ErrorPanel title="Search failed" message={r.message} />;
  const all = type
    ? await toResult(() => unwrap<SearchResult>(api().GET("/search", { params: { query: { q, limit: 1 } } })))
    : r;
  const counts = all.ok ? all.data.counts : r.data.counts;
  const total = Object.values(counts).reduce((a, b) => a + (b ?? 0), 0);
  const types = (Object.keys(TYPE_LABEL) as SearchType[]).filter((t) => counts[t]);
  return (
    <>
      <p className="mb-3 text-sm text-muted-foreground">
        {total} result{total === 1 ? "" : "s"} for <span className="font-medium text-foreground">“{q}”</span> · {r.data.took_ms} ms
      </p>
      {types.length > 0 && (
        <PillTabs
          label="Filter results by type"
          className="mb-5"
          tabs={[
            { href: hrefWith("/wiki", { q }, {}), label: "All", count: total, active: !type },
            ...types.map((t) => ({ href: hrefWith("/wiki", { q }, { type: t }), label: TYPE_LABEL[t].many, count: counts[t], active: type === t })),
          ]}
        />
      )}
      {!r.data.groups.length && (
        <EmptyState icon={Library} title={`Nothing matches “${q}”`}>
          Every word is matched as the start of a word, so try fewer or shorter words.
        </EmptyState>
      )}
      <div className="space-y-6">
        {r.data.groups.map((g) => (
          <section key={g.type} aria-labelledby={`res-${g.type}`}>
            <h2 id={`res-${g.type}`} className="mb-2 flex items-center gap-2 text-sm font-semibold">
              {TYPE_LABEL[g.type].many} <span className="font-normal text-muted-foreground">{g.total}</span>
              {!type && g.total > g.hits.length && (
                <Link href={hrefWith("/wiki", { q }, { type: g.type })} className="ml-auto text-xs font-normal text-primary hover:underline">
                  Show all {g.total}
                </Link>
              )}
            </h2>
            <ul className="divide-y rounded-lg border bg-card shadow-xs">
              {g.hits.map((h) => (
                <li key={`${h.type}-${h.id}`}>
                  <Link href={hitHref(h)} className="flex items-start gap-3 px-3 py-2.5 hover:bg-accent">
                    <TypeIcon type={h.type} kind={h.sub} className="mt-0.5 size-4 shrink-0 text-muted-foreground" />
                    <span className="min-w-0 flex-1">
                      <span className="flex flex-wrap items-baseline gap-x-2">
                        <span className="font-medium">{h.title}</span>
                        {h.type === "alert" && h.sub && <SeverityBadge severity={h.sub as Severity} />}
                        <span className="text-xs text-muted-foreground">
                          {[h.meta, h.date && fmtDate(h.date)].filter(Boolean).join(" · ")}
                        </span>
                      </span>
                      {h.snippet && <Highlight text={h.snippet} className="mt-0.5 line-clamp-2 block text-sm text-muted-foreground" />}
                    </span>
                  </Link>
                </li>
              ))}
            </ul>
          </section>
        ))}
      </div>
    </>
  );
}

/** Public consultations (CREG, ACER): open ones first with days left, then recently closed. Opens the publisher's page. */
export async function BrowseConsultations() {
  const r = await toResult(() => unwrap<{ count: number; consultations: ConsultationRow[] }>(api().GET("/consultations", { params: { query: { limit: 200 } } })));
  if (!r.ok) return <ErrorPanel title="Could not load consultations" message={r.message} />;
  const rows = r.data.consultations;
  if (!rows.length) return <EmptyState icon={Library} title="No consultations yet">They appear once the CREG and ACER consultation sources are approved and collected.</EmptyState>;
  const groups = [
    { key: "open", label: "Open", items: rows.filter((c) => c.status === "open") },
    { key: "closed", label: "Closed", items: rows.filter((c) => c.status !== "open") },
  ].filter((g) => g.items.length);
  const left = (d: number | null) => (d === null ? "open" : d <= 0 ? "closes today" : d === 1 ? "closes tomorrow" : `closes in ${d} days`);
  return (
    <div className="space-y-6">
      {groups.map((g) => (
        <section key={g.key} aria-labelledby={`cons-${g.key}`}>
          <h2 id={`cons-${g.key}`} className="mb-2 text-sm font-semibold">
            {g.label} <span className="font-normal text-muted-foreground">{g.items.length}</span>
          </h2>
          <ul className="grid gap-2 sm:grid-cols-2 xl:grid-cols-3">
            {g.items.map((c) => (
              <li key={c.id}>
                <a
                  href={c.url}
                  target="_blank"
                  rel="noreferrer"
                  className="flex h-full flex-col rounded-lg border bg-card p-3 shadow-xs transition-colors hover:border-primary/50 hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
                >
                  <span className="flex items-baseline gap-2">
                    <span className="min-w-0 flex-1 truncate font-medium">
                      {c.publisher} {c.code}
                    </span>
                    <span className={`shrink-0 text-xs tabular-nums ${c.status === "open" && (c.days_left ?? 99) <= 3 ? "font-semibold text-destructive" : "text-muted-foreground"}`}>
                      {c.status === "open" ? left(c.days_left) : c.deadline ? `closed ${fmtDate(c.deadline)}` : "closed"}
                    </span>
                  </span>
                  <span className="mt-1 line-clamp-2 text-xs text-muted-foreground">{c.title}</span>
                  {c.policy_area && <span className="mt-1 text-xs text-muted-foreground">{c.policy_area}</span>}
                </a>
              </li>
            ))}
          </ul>
        </section>
      ))}
    </div>
  );
}
