import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { CalendarClock, CalendarRange, FileText, LineChart, Tags } from "lucide-react";
import { api, toResult, unwrap } from "@/lib/api/server";
import type { SearchHit, SearchResult, TopicDocument, TopicEvent, TopicRow } from "@/lib/api/models";
import { ErrorPanel } from "@/components/error-panel";
import { ToneBadge, type Tone } from "@/components/tone-badge";
import { ArticleHeader, ArticleLayout, Infobox, Muted, QuoteBlock, Section } from "@/components/wiki/article";
import { wikiHref } from "@/lib/wiki-links";
import { fmtDate } from "@/lib/format";

export async function generateMetadata({ params }: PageProps<"/wiki/topic/[key]">): Promise<Metadata> {
  return { title: `${decodeURIComponent((await params).key)} · Topic · Wiki` };
}

const EVENT_TONE: Record<string, Tone> = { deadline: "danger", consultation: "warning", effective_date: "info", publication: "neutral", decision: "success" };

export default async function TopicPage({ params }: PageProps<"/wiki/topic/[key]">) {
  const key = decodeURIComponent((await params).key);
  const all = await toResult(() => unwrap<TopicRow[]>(api().GET("/topics")));
  if (!all.ok) return <ErrorPanel title="Could not load topics" message={all.message} />;
  const t = all.data.find((x) => x.key === key);
  if (!t) notFound();
  const parent = t.parent ? all.data.find((x) => x.key === t.parent) : null;
  const kids = all.data.filter((x) => x.parent === t.key);

  const [events, docs, ...markets] = await Promise.all([
    toResult(() => unwrap<TopicEvent[]>(api().GET("/topics/{key}/timeline", { params: { path: { key } } }))),
    toResult(() => unwrap<TopicDocument[]>(api().GET("/topics/{key}/documents", { params: { path: { key }, query: { limit: 60 } } }))),
    // related market series: one search per product (GET /markets is slow)
    ...t.products.slice(0, 6).map((p) =>
      toResult(() => unwrap<SearchResult>(api().GET("/search", { params: { query: { q: p, types: "series", limit: 10 } } }))),
    ),
  ]);
  const today = new Date().toISOString().slice(0, 10);
  const ev = events.ok ? events.data : [];
  const upcoming = ev.filter((e) => e.event_date >= today);
  const past = ev.filter((e) => e.event_date < today).reverse();
  const series = [...new Map(markets.flatMap((r) => (r.ok ? r.data.groups.flatMap((g) => g.hits) : [])).map((h): [string, SearchHit] => [h.id, h])).values()];

  const EventItem = ({ e }: { e: TopicEvent }) => (
    <li className="text-sm">
      <p className="flex flex-wrap items-center gap-2">
        <time dateTime={e.event_date} className="w-24 shrink-0 text-xs text-muted-foreground tabular-nums">
          {fmtDate(e.event_date)}
        </time>
        <ToneBadge tone={EVENT_TONE[e.event_type] ?? "neutral"}>{e.event_type.replace(/_/g, " ")}</ToneBadge>
        <span className="font-medium">{e.title}</span>
      </p>
      <div className="sm:pl-[6.5rem]">
        {e.quote && <QuoteBlock>{e.quote}</QuoteBlock>}
        {e.source_id && (
          <Link href={wikiHref.document(e.source_id)} className="mt-0.5 inline-block text-xs text-primary hover:underline">
            {e.publisher}
            {e.document ? `: ${e.document}` : ""}
          </Link>
        )}
      </div>
    </li>
  );

  return (
    <article>
      <ArticleHeader
        icon={Tags}
        title={t.name}
        subtitle={parent ? <>Topic in <Link href={wikiHref.topic(parent.key)} className="text-primary hover:underline">{parent.name}</Link></> : "Topic"}
        back={{ href: "/wiki?tab=topics", label: "Topics" }}
      />
      <ArticleLayout
        infobox={
          <Infobox
            title={t.name}
            items={[
              ["Documents", String(t.documents)],
              ["Dated events", String(t.events)],
              ["Next date", t.next_event ? fmtDate(t.next_event) : null],
              ["Products", t.products.length ? t.products.join(", ") : null],
              ["Keywords", t.keywords.length ? t.keywords.slice(0, 12).join(", ") : null],
            ]}
          />
        }
      >
        <p className="text-[0.95rem] leading-relaxed">{t.description}</p>

        {kids.length > 0 && (
          <Section id="subtopics" title="Sub-topics" icon={Tags} count={kids.length}>
            <ul className="flex flex-wrap gap-2">
              {kids.map((k) => (
                <li key={k.key}>
                  <Link href={wikiHref.topic(k.key)} className="inline-flex items-center gap-1.5 rounded-full border bg-surface px-3 py-1 text-sm hover:border-primary/50 hover:bg-accent">
                    {k.name} <span className="text-xs text-muted-foreground">{k.documents}</span>
                  </Link>
                </li>
              ))}
            </ul>
          </Section>
        )}

        {upcoming.length > 0 && (
          <Section id="upcoming" title="Coming up" icon={CalendarClock} count={upcoming.length} hint="Deadlines, consultations and dates of effect, each quoted from its document.">
            <ol className="space-y-3">
              {upcoming.map((e) => (
                <EventItem key={e.id} e={e} />
              ))}
            </ol>
          </Section>
        )}

        <Section id="timeline" title="Timeline" icon={CalendarRange} count={past.length} hint="Newest first.">
          {past.length ? (
            <ol className="space-y-3">
              {past.slice(0, 40).map((e) => (
                <EventItem key={e.id} e={e} />
              ))}
            </ol>
          ) : (
            <Muted>No dated event verified for this topic yet.</Muted>
          )}
        </Section>

        {series.length > 0 && (
          <Section id="markets" title="Market data" icon={LineChart} count={series.length}>
            <ul className="flex flex-wrap gap-2">
              {series.map((m) => (
                <li key={m.id}>
                  <Link href={wikiHref.series(m.id)} className="inline-flex items-center gap-1.5 rounded-md border bg-surface px-2.5 py-1 text-sm hover:border-primary/50 hover:bg-accent">
                    {m.title} <span className="text-xs text-muted-foreground">{m.meta}</span>
                  </Link>
                </li>
              ))}
            </ul>
          </Section>
        )}

        <Section wide id="documents" title="Documents" icon={FileText} count={docs.ok ? docs.data.length : undefined}>
          {!docs.ok ? (
            <ErrorPanel message={docs.message} />
          ) : docs.data.length ? (
            <ul className="divide-y rounded-lg border bg-card shadow-xs">
              {docs.data.map((d) => (
                <li key={`${d.source_id}-${d.topic_key}`}>
                  <Link href={wikiHref.document(d.source_id)} className="block px-3 py-2 text-sm hover:bg-accent">
                    <span className="flex items-baseline gap-3">
                      <span className="w-24 shrink-0 text-xs text-muted-foreground tabular-nums">{fmtDate(d.published_at)}</span>
                      <span className="min-w-0 flex-1 truncate">{d.title ?? d.url}</span>
                      <span className="hidden shrink-0 text-xs text-muted-foreground sm:inline">{d.publisher}</span>
                    </span>
                    {d.evidence && <span className="mt-0.5 block truncate text-xs text-muted-foreground sm:pl-[7.5rem]">{d.method === "rules" ? "matched: " : ""}{d.evidence}</span>}
                  </Link>
                </li>
              ))}
            </ul>
          ) : (
            <Muted>No document placed in this topic yet.</Muted>
          )}
        </Section>
      </ArticleLayout>
    </article>
  );
}
