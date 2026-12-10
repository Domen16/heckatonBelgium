import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { BellRing, Cpu, FileText, Globe2, History, Network, ScrollText, Tags } from "lucide-react";
import { api, toResult, unwrap } from "@/lib/api/server";
import type { DocumentDetail, Severity } from "@/lib/api/models";
import { ErrorPanel } from "@/components/error-panel";
import { SeverityBadge } from "@/components/severity-badge";
import { ToneBadge } from "@/components/tone-badge";
import { Button } from "@/components/ui/button";
import { ArticleHeader, ArticleLayout, Infobox, Muted, OriginalLink, QuoteBlock, Section } from "@/components/wiki/article";
import { wikiHref } from "@/lib/wiki-links";
import { fmtDate, fmtDateTime } from "@/lib/format";

const load = (sid: number) => toResult(() => unwrap<DocumentDetail>(api().GET("/documents/{sid}", { params: { path: { sid } } })));

export async function generateMetadata({ params }: PageProps<"/wiki/doc/[id]">): Promise<Metadata> {
  const sid = Number((await params).id);
  const r = Number.isInteger(sid) && sid > 0 ? await load(sid) : null;
  return { title: r?.ok ? `${r.data.title ?? "Document"} · Wiki` : "Document · Wiki" };
}

const EntityA = ({ id, name, self }: { id: number; name: string; self?: number | null }) =>
  id === self ? (
    <span className="font-semibold">{name}</span>
  ) : (
    <Link href={wikiHref.entity(id)} className="font-medium text-primary hover:underline">
      {name}
    </Link>
  );

export default async function DocumentPage({ params }: PageProps<"/wiki/doc/[id]">) {
  const sid = Number((await params).id);
  if (!Number.isInteger(sid) || sid <= 0) notFound();
  const r = await load(sid);
  if (!r.ok && r.status === 404) notFound();
  if (!r.ok) return <ErrorPanel title="Could not load this document" message={r.message} />;
  const d = r.data;
  const facts = d.facts.filter((f) => f.predicate !== "mentions");
  const mentions = d.facts.filter((f) => f.predicate === "mentions");

  return (
    <article>
      <ArticleHeader
        icon={FileText}
        color="var(--kind-document)"
        title={d.title ?? d.url}
        subtitle={
          <>
            {d.kind ?? "document"} · {d.publisher}
            {d.published_at && <> · published {fmtDate(d.published_at)}</>}
          </>
        }
        back={{ href: "/wiki?tab=documents", label: "Documents" }}
      />
      {d.current_id !== d.id && (
        <p className="mb-4 rounded-md border border-warning/40 bg-warning/10 px-3 py-2 text-sm">
          This is an older version. <Link href={wikiHref.document(d.current_id)} className="text-primary hover:underline">Open the current version</Link>.
        </p>
      )}
      <ArticleLayout
        infobox={
          <Infobox
            title="Document"
            items={[
              ["Publisher", d.publisher],
              ["Kind", d.kind],
              ["Published", d.published_at ? fmtDate(d.published_at) : null],
              ["Fetched", fmtDateTime(d.fetched_at)],
              ["Source", d.registry_id ? <Link href={wikiHref.source(d.registry_id)} className="text-primary hover:underline">{d.registry_name ?? `#${d.registry_id}`}</Link> : null],
              ["Topics", d.topics.length ? String(d.topics.length) : null],
              ["Facts", String(d.facts.length)],
              ["Versions", d.versions.length > 1 ? String(d.versions.length) : null],
            ]}
          >
            <OriginalLink url={d.url}>Open the original</OriginalLink>
            {d.entity_id && (
              <Button size="sm" variant="outline" asChild>
                <Link href={`/graph?entity=${d.entity_id}`}>
                  <Network aria-hidden /> In the graph
                </Link>
              </Button>
            )}
          </Infobox>
        }
      >
        {d.topics.length > 0 && (
          <Section id="topics" title="Topics" icon={Tags}>
            <ul className="flex flex-wrap gap-2">
              {d.topics.map((t) => (
                <li key={t.topic_key}>
                  <Link href={wikiHref.topic(t.topic_key)} title={t.evidence ?? undefined} className="inline-flex items-center gap-1.5 rounded-full border bg-surface px-3 py-1 text-sm hover:border-primary/50 hover:bg-accent">
                    {t.name} <span className="text-xs text-muted-foreground tabular-nums">{Math.round(Number(t.confidence) * 100)}%</span>
                  </Link>
                </li>
              ))}
            </ul>
          </Section>
        )}

        {facts.length > 0 && (
          <Section id="facts" title="Facts taken from it" icon={ScrollText} count={facts.length} hint="Each one quotes this document and passed the checks.">
            <ul className="space-y-3 text-sm">
              {facts.map((f) => (
                <li key={f.id}>
                  <EntityA id={f.source} name={f.source_name} /> {f.predicate.replace(/_/g, " ")} <EntityA id={f.target} name={f.target_name} />
                  {f.detail && <span className="text-muted-foreground"> ({f.detail})</span>}
                  {f.happened_at && <span className="text-muted-foreground">, {fmtDate(f.happened_at)}</span>}{" "}
                  <ToneBadge tone="success">{f.verdict === "by_code" ? "checked by code" : "verified"}</ToneBadge>
                  {f.quote && <QuoteBlock>{f.quote}</QuoteBlock>}
                </li>
              ))}
            </ul>
          </Section>
        )}

        {mentions.length > 0 && (
          <Section id="mentions" title="Mentions" icon={Network} count={mentions.length}>
            <ul className="flex flex-wrap gap-1.5">
              {mentions.map((m) => (
                <li key={m.id}>
                  <Link href={wikiHref.entity(m.target)} className="inline-flex rounded-md border bg-surface px-2 py-0.5 text-sm hover:border-primary/50 hover:bg-accent">
                    {m.target_name}
                  </Link>
                </li>
              ))}
            </ul>
          </Section>
        )}

        {d.alerts.length > 0 && (
          <Section id="alerts" title="Alerts it raised" icon={BellRing} count={d.alerts.length}>
            <ul className="space-y-2 text-sm">
              {d.alerts.map((a) => (
                <li key={a.id} className="flex items-start gap-2">
                  <SeverityBadge severity={a.severity as Severity} />
                  <Link href={wikiHref.alert(a.id)} className="min-w-0 flex-1 text-primary hover:underline">
                    {a.title}
                  </Link>
                  <span className="shrink-0 text-xs text-muted-foreground">{fmtDate(a.happened_from)}</span>
                </li>
              ))}
            </ul>
          </Section>
        )}

        {d.tech_signals.length > 0 && (
          <Section id="tech" title="Technology signals" icon={Cpu} count={d.tech_signals.length}>
            <ul className="space-y-3 text-sm">
              {d.tech_signals.map((t) => (
                <li key={t.id}>
                  <p>
                    <span className="font-medium">{t.title}</span>{" "}
                    <span className="text-muted-foreground">
                      · {t.technology} · {t.kind}
                      {t.value != null && <> · {t.value} {t.unit}</>}
                      {t.event_date && <> · {fmtDate(t.event_date)}</>}
                      {t.regions.length > 0 && <> · {t.regions.join(", ")}</>}
                    </span>
                  </p>
                  <QuoteBlock>{t.quote}</QuoteBlock>
                </li>
              ))}
            </ul>
          </Section>
        )}

        {(d.geo_signals?.length ?? 0) > 0 && (
          <Section id="geo" title="Geopolitical signals" icon={Globe2} count={d.geo_signals!.length}>
            <ul className="space-y-3 text-sm">
              {d.geo_signals!.map((g) => (
                <li key={g.id}>
                  <p>
                    <span className="font-medium">{g.title}</span>{" "}
                    <span className="text-muted-foreground">
                      · {g.theme} · {g.kind}
                      {g.value != null && <> · {g.value} {g.unit}</>}
                      {g.event_date && <> · {fmtDate(g.event_date)}</>}
                      {g.regions.length > 0 && <> · {g.regions.join(", ")}</>}
                    </span>
                  </p>
                  <QuoteBlock>{g.quote}</QuoteBlock>
                </li>
              ))}
            </ul>
          </Section>
        )}

        <Section wide id="text" title="Text" icon={FileText} hint={d.chunks.length ? "As collected, in the parts the search and the agents read." : undefined}>
          {d.chunks.length ? (
            <div className="space-y-3 text-sm leading-relaxed whitespace-pre-line">
              {d.chunks.map((c) => (
                <p key={c.id} id={`part-${c.chunk_index}`}>
                  {c.text}
                </p>
              ))}
            </div>
          ) : (
            <Muted>No text was stored for this document (data files keep their values as claims instead).</Muted>
          )}
        </Section>

        {d.versions.length > 1 && (
          <Section id="versions" title="Versions" icon={History} count={d.versions.length}>
            <ul className="space-y-1 text-sm">
              {d.versions.map((v) => (
                <li key={v.id}>
                  {v.id === d.id ? (
                    <span className="font-medium">{fmtDateTime(v.fetched_at)} (this one)</span>
                  ) : (
                    <Link href={wikiHref.document(v.id)} className="text-primary hover:underline">
                      {fmtDateTime(v.fetched_at)}
                    </Link>
                  )}
                </li>
              ))}
            </ul>
          </Section>
        )}
      </ArticleLayout>
    </article>
  );
}
