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

const Grid = ({ children }: { children: React.ReactNode }) => <ul className="grid gap-2 sm:grid-cols-2 xl:grid-cols-3 2xl:grid-cols-4">{children}</ul>;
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
      <ul className="grid rounded-lg border bg-card shadow-xs xl:grid-cols-2 [&>li]:border-b">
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
    <ul className="grid rounded-lg border bg-card shadow-xs xl:grid-cols-2 [&>li]:border-b">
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
      <div className="grid items-start gap-6 xl:grid-cols-2">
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
          <ul className="grid gap-2 sm:grid-cols-2 xl:grid-cols-3 2xl:grid-cols-4">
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

interface CompareCell { mean: number | null; min: number | null; max: number | null; points: number; complete: boolean | null; min_claim_id: number | null; max_claim_id: number | null }
interface CompareResult {
  market: string; label: string; unit: string; note: string;
  markets: Record<string, string>;
  countries: { country: string; series: string; name: string | null; status: string; provider: string | null }[];
  days: { day: string; countries: Record<string, CompareCell>; be_minus_neighbours_mean: number | null }[];
}

const num = (v: number | null | undefined) => (v === null || v === undefined ? "–" : Number(v).toLocaleString("en-GB", { maximumFractionDigits: 1 }));

/** Belgium vs its neighbours: one market, the same published metric per country, per UTC day (GET /markets/compare). */
export async function BrowseCompare({ market }: { market?: string }) {
  const r = await toResult(() =>
    unwrap<CompareResult>(api().GET("/markets/compare", { params: { query: { market: market ?? "day_ahead", days: 14 } } })),
  );
  if (!r.ok) return <ErrorPanel title="Could not load the comparison" message={r.message} />;
  const d = r.data;
  const cols = d.countries.map((c) => c.country);
  const hasGap = d.days.some((x) => x.be_minus_neighbours_mean !== null);
  return (
    <div className="space-y-4">
      <PillTabs
        label="Market"
        tabs={Object.entries(d.markets).map(([k, label]) => ({ href: hrefWith("/wiki", { tab: "compare" }, { market: k }), label, active: k === d.market }))}
      />
      {!d.days.length ? (
        <EmptyState icon={Library} title="No data yet">These series fill once their sources are approved and collected.</EmptyState>
      ) : (
        <div className="overflow-x-auto rounded-lg border bg-card">
          <table className="w-full text-sm tabular-nums">
            <caption className="px-3 pt-3 pb-1 text-left text-xs text-muted-foreground">
              {d.label}, daily mean ({d.unit}); hover a value for that day&apos;s min and max. {d.note}
            </caption>
            <thead>
              <tr className="border-b text-xs text-muted-foreground">
                <th scope="col" className="px-3 py-2 text-left font-medium">Day (UTC)</th>
                {d.countries.map((c) => (
                  <th key={c.country} scope="col" className={`px-3 py-2 text-right font-medium ${c.country === "BE" ? "text-foreground" : ""}`}>
                    <Link href={wikiHref.series(c.series)} className="hover:underline" title={c.name ?? c.series}>
                      {c.country}
                    </Link>
                  </th>
                ))}
                {hasGap && <th scope="col" className="px-3 py-2 text-right font-medium">BE − neighbours</th>}
              </tr>
            </thead>
            <tbody>
              {d.days.map((row) => (
                <tr key={row.day} className="border-b last:border-0">
                  <th scope="row" className="px-3 py-1.5 text-left font-normal">{fmtDate(row.day)}</th>
                  {cols.map((c) => {
                    const v = row.countries[c];
                    return (
                      <td key={c} className={`px-3 py-1.5 text-right ${c === "BE" ? "font-semibold" : ""} ${v && v.complete === false ? "text-muted-foreground" : ""}`}
                          title={v ? `min ${num(v.min)} · max ${num(v.max)} · ${v.points} values${v.complete === false ? " (day not complete)" : ""}` : "no published data"}>
                        {num(v?.mean)}
                      </td>
                    );
                  })}
                  {hasGap && (
                    <td className={`px-3 py-1.5 text-right ${(row.be_minus_neighbours_mean ?? 0) > 0 ? "text-destructive" : ""}`}>
                      {row.be_minus_neighbours_mean === null ? "–" : `${row.be_minus_neighbours_mean > 0 ? "+" : ""}${num(row.be_minus_neighbours_mean)}`}
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

interface MatrixPosition { id: number; stance: string; statement: string; quote: string | null; publisher: string; title: string | null; url: string | null; published_at: string | null; own_source: boolean }
interface MatrixCell { company_id: number; company: string; topic: string; stance: string; counts: Record<string, number>; positions: MatrixPosition[]; wordings?: string[] }
interface MatrixResponse { company_id: number | null; company: string; topic: string; consultations: { consultation_id: number; publisher: string; code: string | null; title: string; url: string; status: string; deadline: string | null; quote: string }[] }
interface MatrixResult { companies: { id: number | null; name: string }[]; topics: string[]; cells: MatrixCell[]; responses?: MatrixResponse[]; stances: string[]; positions: number; note: string }

const STANCE: Record<string, { label: string; cls: string }> = {
  supports: { label: "Supports", cls: "bg-success-soft text-success border-success/30" },
  asks_for: { label: "Asks for", cls: "bg-brand-soft text-brand-strong border-primary/30" },
  concerned: { label: "Concerned", cls: "bg-warning-soft text-foreground border-warning/40" },
  opposes: { label: "Opposes", cls: "bg-danger-soft text-danger border-danger/30" },
  neutral: { label: "Neutral", cls: "bg-muted text-muted-foreground border-border" },
};
const stanceOf = (s: string) => STANCE[s] ?? { label: s, cls: "bg-muted text-muted-foreground border-border" };
const slug = (s: string) => s.toLowerCase().replace(/[^a-z0-9]+/g, "-");
const cellId = (c: { company_id: number | null; company: string; topic: string }) => `pos-${c.company_id ?? slug(c.company)}-${slug(c.topic)}`;
const respId = (c: MatrixResponse) => `resp-${c.company_id ?? slug(c.company)}-${slug(c.topic)}`;

/** Stakeholder matrix: organisation x topic -> stance, each from verified positions with their quotes (GET /positions/matrix). */
export async function BrowseStakeholders({ neutral }: { neutral?: boolean }) {
  const r = await toResult(() => unwrap<MatrixResult>(api().GET("/positions/matrix", { params: { query: { include_neutral: !!neutral } } })));
  if (!r.ok) return <ErrorPanel title="Could not load the stakeholder matrix" message={r.message} />;
  const d = r.data;
  const responses = d.responses ?? [];
  if (!d.cells.length && !responses.length) return <EmptyState icon={Library} title="No positions yet">They appear once the Companies agent has read the organisations&apos; documents.</EmptyState>;
  const cell = (cid: number | null, t: string) => (cid == null ? undefined : d.cells.find((c) => c.company_id === cid && c.topic === t));
  const resp = (co: { id: number | null; name: string }, t: string) =>
    responses.find((c) => c.topic === t && (co.id != null ? c.company_id === co.id : c.company_id == null && c.company === co.name));
  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center gap-2 text-xs">
        {d.stances.map((s) => (
          <span key={s} className={`rounded-full border px-2 py-0.5 ${stanceOf(s).cls}`}>{stanceOf(s).label}</span>
        ))}
        <span className="rounded-full border border-dashed px-2 py-0.5 text-muted-foreground">Responded to a consultation</span>
        <span className="text-muted-foreground">· {d.positions} positions · {responses.length} consultation responses</span>
        <Link href={hrefWith("/wiki", { tab: "stakeholders" }, { neutral: neutral ? undefined : "1" })} className="ml-auto text-brand-strong hover:underline">
          {neutral ? "Hide neutral statements" : "Show neutral statements"}
        </Link>
      </div>
      <div className="overflow-x-auto rounded-lg border bg-card">
        <table className="text-sm">
          <caption className="px-3 pt-3 pb-1 text-left text-xs text-muted-foreground">Organisation × topic: the stance stated most often. Similar topic labels are merged into one column. A dashed cell means the organisation answered a public consultation on the topic; its answer is not read, so no stance is shown.</caption>
          <thead>
            <tr className="border-b text-xs text-muted-foreground">
              <th scope="col" className="sticky left-0 bg-card px-3 py-2 text-left font-medium">Organisation</th>
              {d.topics.map((t) => (
                <th key={t} scope="col" className="min-w-28 px-2 py-2 text-left align-bottom font-medium">{t}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {d.companies.map((co) => (
              <tr key={co.id ?? co.name} className="border-b last:border-0">
                <th scope="row" className="sticky left-0 bg-card px-3 py-2 text-left font-medium whitespace-nowrap">
                  {co.id != null ? <Link href={wikiHref.entity(co.id)} className="hover:underline">{co.name}</Link>
                    : <span title="Named in a consultation's respondents list; not yet in the knowledge graph">{co.name}</span>}
                </th>
                {d.topics.map((t) => {
                  const c = cell(co.id, t);
                  const rs = resp(co, t);
                  const n = c ? Object.values(c.counts).reduce((a, b) => a + b, 0) : 0;
                  return (
                    <td key={t} className="px-2 py-1.5">
                      {!c && rs && (
                        <a href={`#${respId(rs)}`} className="inline-block rounded border border-dashed px-1.5 py-0.5 text-xs whitespace-nowrap text-muted-foreground"
                           title={rs.consultations.map((x) => `${x.publisher} ${x.code ?? ""}`).join(", ")}>
                          Responded{rs.consultations.length > 1 ? ` (${rs.consultations.length})` : ""}
                        </a>
                      )}
                      {c && (
                        <a href={`#${cellId(c)}`} className={`inline-block rounded border px-1.5 py-0.5 text-xs whitespace-nowrap ${stanceOf(c.stance).cls}`}
                           title={Object.entries(c.counts).map(([s, k]) => `${stanceOf(s).label}: ${k}`).join(", ")}>
                          {stanceOf(c.stance).label}{n > 1 ? ` (${n})` : ""}
                        </a>
                      )}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <section aria-labelledby="pos-list" className="space-y-3">
        <h2 id="pos-list" className="text-sm font-semibold">The positions behind the matrix</h2>
        <div className="grid items-start gap-3 lg:grid-cols-2 2xl:grid-cols-3">
        {d.cells.map((c) => (
          <div key={cellId(c)} id={cellId(c)} className="scroll-mt-24 rounded-lg border bg-card p-3">
            <p className="mb-2 text-sm font-medium">{c.company} · <span className="text-muted-foreground">{c.topic}</span></p>
            {!!c.wordings?.length && <p className="-mt-1 mb-2 text-xs text-muted-foreground">Also worded as: {c.wordings.join(" · ")}</p>}
            <ul className="space-y-2">
              {c.positions.map((p) => (
                <li key={p.id} className="text-sm">
                  <span className={`mr-1.5 rounded border px-1.5 py-0.5 text-xs ${stanceOf(p.stance).cls}`}>{stanceOf(p.stance).label}</span>
                  {p.statement}
                  {p.quote && <blockquote className="mt-1 border-l-2 pl-2 text-xs text-muted-foreground italic">“{p.quote}”</blockquote>}
                  <p className="mt-0.5 text-xs text-muted-foreground">
                    {p.own_source ? "Own publication" : `Reported by ${p.publisher}`} · {fmtDate(p.published_at)}
                    {p.url && (<> · <a href={p.url} target="_blank" rel="noreferrer" className="text-brand-strong hover:underline">{p.title ?? "source"}</a></>)}
                  </p>
                </li>
              ))}
            </ul>
          </div>
        ))}
        </div>
        <p className="text-xs text-muted-foreground">{d.note}</p>
      </section>
      {!!responses.length && (
        <section aria-labelledby="resp-list" className="space-y-3">
          <h2 id="resp-list" className="text-sm font-semibold">Who answered public consultations</h2>
          <div className="grid items-start gap-3 lg:grid-cols-2 2xl:grid-cols-3">
          {responses.map((c) => (
            <div key={respId(c)} id={respId(c)} className="scroll-mt-24 rounded-lg border border-dashed bg-card p-3">
              <p className="mb-2 text-sm font-medium">{c.company} · <span className="text-muted-foreground">{c.topic}</span></p>
              <ul className="space-y-2">
                {c.consultations.map((x) => (
                  <li key={x.consultation_id} className="text-sm">
                    <a href={x.url} target="_blank" rel="noreferrer" className="text-brand-strong hover:underline">{x.publisher} {x.code ?? ""}</a>{" "}
                    <span className="text-muted-foreground">{x.title}</span>
                    <blockquote className="mt-1 border-l-2 pl-2 text-xs text-muted-foreground italic">“{x.quote}”</blockquote>
                    <p className="mt-0.5 text-xs text-muted-foreground">Listed by the regulator as a respondent · {x.status} · deadline {fmtDate(x.deadline)}</p>
                  </li>
                ))}
              </ul>
            </div>
          ))}
          </div>
        </section>
      )}
    </div>
  );
}
