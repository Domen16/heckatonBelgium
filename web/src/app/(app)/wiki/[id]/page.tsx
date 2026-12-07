import type { Metadata } from "next";
import Link from "next/link";
import { notFound, redirect } from "next/navigation";
import { BellRing, CalendarRange, Library, ListTree, MessageSquareQuote, Network, Quote, Share2 } from "lucide-react";
import { api, toResult, unwrap } from "@/lib/api/server";
import type { CompanyProfile, CompanyTimelineItem, EntityDetail, PositionGroup } from "@/lib/api/models";
import { buildArticle, mayBeCompany } from "@/lib/domain/wiki";
import { BackLink } from "@/components/back-link";
import { ErrorPanel } from "@/components/error-panel";
import { DefinitionList } from "@/components/definition-list";
import { Button } from "@/components/ui/button";
import { SeverityBadge } from "@/components/severity-badge";
import { ToneBadge, type Tone } from "@/components/tone-badge";
import { groupStyle, type GroupKey } from "@/components/graph/kinds";
import { fmtDate } from "@/lib/format";
import { safeHttpUrl } from "@/lib/url";
import { FactList, References, RelatedList, Timeline } from "./article-parts";

const getEntity = (eid: number) =>
  toResult(() => unwrap<EntityDetail>(api().GET("/graph/entity/{eid}", { params: { path: { eid } } })));

export async function generateMetadata({ params }: PageProps<"/wiki/[id]">): Promise<Metadata> {
  const eid = Number((await params).id);
  const r = Number.isInteger(eid) && eid > 0 ? await getEntity(eid) : null;
  return { title: r?.ok ? `${r.data.name} · Wiki` : "Wiki" };
}

/** Company extras (profile, positions, timeline). A bubble that is not a tracked company has none: null. */
async function companyExtras(cid: number) {
  const [profile, positions, timeline] = await Promise.all([
    toResult(() => unwrap<CompanyProfile>(api().GET("/companies/{cid}", { params: { path: { cid } } }))),
    toResult(() => unwrap<PositionGroup[]>(api().GET("/companies/{cid}/positions", { params: { path: { cid }, query: { group: "topic" } } }))),
    toResult(() => unwrap<CompanyTimelineItem[]>(api().GET("/companies/{cid}/timeline", { params: { path: { cid } } }))),
  ]);
  if (!profile.ok) return null;
  return {
    profile: profile.data,
    positions: positions.ok ? positions.data : [],
    timeline: timeline.ok ? timeline.data : null,
  };
}

const STANCE: Record<string, { label: string; tone: Tone }> = {
  supports: { label: "Supports", tone: "success" },
  opposes: { label: "Opposes", tone: "danger" },
  asks_for: { label: "Asks for", tone: "info" },
  concerned: { label: "Concerned", tone: "warning" },
  neutral: { label: "Neutral", tone: "neutral" },
};
const stance = (s: string) => STANCE[s] ?? { label: s, tone: "neutral" as Tone };

export default async function WikiArticle({ params }: PageProps<"/wiki/[id]">) {
  const eid = Number((await params).id);
  if (!Number.isInteger(eid) || eid <= 0) notFound();
  const r = await getEntity(eid);
  if (!r.ok && r.status === 404) notFound();
  if (!r.ok) return <ErrorPanel title="Could not load this page" message={r.message} />;
  const d = r.data;
  if (d.id !== eid) redirect(`/wiki/${d.id}`); // merged into another bubble: its page is the real one

  const co = mayBeCompany(d.kind) ? await companyExtras(d.id) : null;
  const a = buildArticle(d, co?.timeline);
  const st = groupStyle(d.kind);
  const Icon = st.icon;
  const kind = st.key as GroupKey;
  const aliases = d.aliases.filter((x) => x !== d.name);
  const markets = d.neighbours.filter((n) => n.kind === "product");

  const toc = [
    co?.positions.length ? { id: "positions", label: "Positions" } : null,
    ...a.sections.map((s) => ({ id: s.key, label: s.title })),
    co?.profile.alerts.length ? { id: "alerts", label: "Recent alerts" } : null,
    a.timeline.length ? { id: "timeline", label: "Timeline" } : null,
    a.related.length ? { id: "related", label: "Related pages" } : null,
    a.refs.length ? { id: "references", label: "References" } : null,
  ].filter((x): x is { id: string; label: string } => !!x);

  return (
    <article>
      <BackLink href="/wiki">Wiki</BackLink>
      <header className="mb-4 flex items-start gap-3 border-b pb-4">
        <span className="grid size-12 shrink-0 place-items-center rounded-lg" style={{ background: `color-mix(in oklab, var(--kind-${kind}) 16%, var(--card))` }}>
          <Icon className="size-6" style={{ color: `var(--kind-${kind})` }} aria-hidden />
        </span>
        <div className="min-w-0">
          <h1 className="font-heading text-2xl font-semibold tracking-tight">{d.name}</h1>
          <p className="mt-0.5 text-sm text-muted-foreground">
            {st.singular}
            {d.country && <> · {d.country}</>}
            {aliases.length > 0 && <> · also known as {aliases.join(", ")}</>}
          </p>
        </div>
      </header>

      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_18rem]">
        <aside className="order-first space-y-4 lg:order-last" aria-label="Infobox">
          <div className="rounded-lg border bg-card p-4 shadow-xs">
            <h2 className="mb-3 text-sm font-semibold">{d.name}</h2>
            <DefinitionList
              items={[
                ["Kind", st.singular],
                ["Type", co?.profile.org_type ? co.profile.org_type.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase()) : null],
                ["Country", d.country],
                ["Markets", markets.length ? markets.map((m) => m.name).join(", ") : null],
                ["Verified facts", String(d.lines.length)],
                ["Sources", String(a.refs.length)],
                ["Refused lines", d.rejected_lines ? String(d.rejected_lines) : null],
                ["Watched by", co ? `${co.profile.watchers} watch${co.profile.watchers === 1 ? "" : "es"}` : null],
                ["Added by", d.created_by ?? "graph extractor"],
              ]}
            />
            {d.description && (
              <p className="mt-3 border-t pt-3 text-xs text-muted-foreground">
                <span className="font-medium">Extractor note (not verified):</span> {d.description}
              </p>
            )}
            <div className="mt-3 flex flex-wrap gap-2 border-t pt-3">
              <Button size="sm" variant="outline" asChild>
                <Link href={`/graph?entity=${d.id}`}>
                  <Network aria-hidden /> Open in graph
                </Link>
              </Button>
            </div>
          </div>
          {toc.length > 1 && (
            <nav aria-label="Contents" className="hidden rounded-lg border bg-card p-4 shadow-xs lg:block">
              <h2 className="mb-2 flex items-center gap-1.5 text-sm font-semibold">
                <ListTree className="size-4 text-primary" aria-hidden /> Contents
              </h2>
              <ol className="list-decimal space-y-1 pl-5 text-sm">
                {toc.map((t) => (
                  <li key={t.id}>
                    <a href={`#${t.id}`} className="text-primary hover:underline">
                      {t.label}
                    </a>
                  </li>
                ))}
              </ol>
            </nav>
          )}
        </aside>

        <div className="min-w-0 space-y-7">
          <p className="text-[0.95rem] leading-relaxed">{a.lead}</p>

          {co && co.positions.length > 0 && (
            <Section id="positions" title="Positions" icon={MessageSquareQuote} hint="What it said on each topic, verified against its own words.">
              <ul className="space-y-3">
                {co.positions.map((g) => {
                  const latest = g.positions[0];
                  const s = stance(g.latest_stance);
                  const href = safeHttpUrl(latest?.url);
                  return (
                    <li key={g.topic_key} className="rounded-lg border bg-card p-3 text-sm shadow-xs">
                      <p className="flex flex-wrap items-center gap-2">
                        <span className="font-semibold">{g.topic}</span>
                        <ToneBadge tone={s.tone}>{s.label}</ToneBadge>
                        {g.changed && <ToneBadge tone="warning">Stance changed</ToneBadge>}
                        <span className="text-xs text-muted-foreground">
                          {g.count} statement{g.count === 1 ? "" : "s"}
                          {g.latest_at && <>, latest {fmtDate(g.latest_at)}</>}
                        </span>
                      </p>
                      {latest && (
                        <>
                          <p className="mt-1.5 leading-relaxed">{latest.statement}</p>
                          {latest.quote && (
                            <blockquote className="mt-1 border-l-2 border-primary/40 pl-2 text-xs text-foreground/80 italic">&ldquo;{latest.quote}&rdquo;</blockquote>
                          )}
                          {href && (
                            <a href={href} target="_blank" rel="noopener noreferrer" className="mt-1 inline-block text-xs text-primary hover:underline">
                              {latest.publisher ?? "Source"}
                              {latest.title ? `: ${latest.title}` : ""}
                            </a>
                          )}
                        </>
                      )}
                      {g.stance_path.length > 1 && (
                        <p className="mt-1.5 text-xs text-muted-foreground">
                          History: {g.stance_path.map((p) => `${stance(p.stance).label} (${fmtDate(p.from)})`).join(" → ")}
                        </p>
                      )}
                    </li>
                  );
                })}
              </ul>
            </Section>
          )}

          {a.sections.map((s) => (
            <Section key={s.key} id={s.key} title={s.title} icon={Quote}>
              <FactList facts={s.facts} d={d} />
            </Section>
          ))}
          {!a.sections.length && (
            <p className="rounded-lg border border-dashed bg-surface px-4 py-6 text-center text-sm text-muted-foreground">
              No verified fact yet. Facts appear here once the extractor has quoted an approved source and the verifier has accepted it.
            </p>
          )}

          {co && co.profile.alerts.length > 0 && (
            <Section id="alerts" title="Recent alerts" icon={BellRing}>
              <ul className="space-y-2 text-sm">
                {co.profile.alerts.map((al) => (
                  <li key={al.id} className="flex items-start gap-2">
                    <SeverityBadge severity={al.severity} />
                    <span className="min-w-0 flex-1 leading-snug">
                      {al.summary}
                      {al.happened_from && <span className="text-muted-foreground">, {fmtDate(al.happened_from)}</span>}
                    </span>
                  </li>
                ))}
              </ul>
            </Section>
          )}

          {a.timeline.length > 0 && (
            <Section id="timeline" title="Timeline" icon={CalendarRange}>
              <Timeline items={a.timeline} />
            </Section>
          )}

          {a.related.length > 0 && (
            <Section id="related" title="Related pages" icon={Share2}>
              <RelatedList related={a.related} />
            </Section>
          )}

          {a.refs.length > 0 && (
            <Section id="references" title="References" icon={Library} hint="Each source once, with the exact words quoted from it.">
              <References refs={a.refs} />
            </Section>
          )}
        </div>
      </div>
    </article>
  );
}

function Section({
  id,
  title,
  icon: Icon,
  hint,
  children,
}: {
  id: string;
  title: string;
  icon: React.ComponentType<{ className?: string }>;
  hint?: string;
  children: React.ReactNode;
}) {
  return (
    <section id={id} aria-labelledby={`${id}-h`} className="scroll-mt-20">
      <h2 id={`${id}-h`} className="mb-2 flex items-center gap-2 border-b pb-1.5 text-lg font-semibold">
        <Icon className="size-4 text-primary" aria-hidden /> {title}
      </h2>
      {hint && <p className="-mt-1 mb-2 text-xs text-muted-foreground">{hint}</p>}
      {children}
    </section>
  );
}

