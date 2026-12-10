import type { Metadata } from "next";
import { requestNow } from "@/lib/clock";
import Link from "next/link";
import { CalendarClock, Landmark, Tags } from "lucide-react";
import { api, can, getMe, toResult, unwrap } from "@/lib/api/server";
import type { EntitySummary, IntelCard, TopicEvent, TopicRow } from "@/lib/api/models";
import { AreaHeader } from "@/components/area/area-header";
import { StatTiles } from "@/components/area/stat-tiles";
import { CardsError, loadCards, MineToggle, WhatChanged } from "@/components/area/what-changed";
import { Panel } from "@/components/panel";
import { ToneBadge, type Tone } from "@/components/tone-badge";
import { areaByKey } from "@/lib/areas";
import { fixMojibake } from "@/lib/text";
import { wikiHref } from "@/lib/wiki-links";
import { fmtDate } from "@/lib/format";
import { safeHttpUrl } from "@/lib/url";

export const metadata: Metadata = { title: "Regulation" };

const DAY = 86_400_000;
const KIND: Record<string, { label: string; tone: Tone }> = {
  consultation_open: { label: "consultation", tone: "warning" },
  topic_consultation: { label: "consultation", tone: "warning" },
  topic_deadline: { label: "deadline", tone: "danger" },
  topic_effective_date: { label: "takes effect", tone: "info" },
  topic_decision: { label: "decision", tone: "success" },
  topic_publication: { label: "publication", tone: "neutral" },
  consultation_closed: { label: "closed", tone: "neutral" },
};

const cardHref = (c: IntelCard) => (c.tags.topics[0] ? wikiHref.topic(c.tags.topics[0]) : undefined);

export default async function RegulationArea({ searchParams }: PageProps<"/areas/regulation">) {
  const mine = (await searchParams).mine === "1";
  const area = areaByKey("regulation");
  const [me, cards, topics, upcoming, regulators] = await Promise.all([
    getMe(),
    loadCards(area.categories, 200, mine),
    toResult(() => unwrap<TopicRow[]>(api().GET("/topics"))),
    toResult(() => unwrap<(TopicEvent & { days_left: number })[]>(api().GET("/topics/upcoming", { params: { query: { days: 120 } } }))),
    toResult(() => unwrap<EntitySummary[]>(api().GET("/graph/entities", { params: { query: { kind: "regulator", limit: 50 } } }))),
  ]);
  const canAsk = can(me, "ask");
  const now = requestNow();
  const future = (c: IntelCard) => c.happened_at != null && Date.parse(c.happened_at) >= now - DAY / 2;
  const open = cards.cards.filter((c) => c.kind === "consultation_open");
  const soon = open.filter((c) => c.happened_at && Date.parse(c.happened_at) - now <= 7 * DAY);
  const decisions = cards.cards.filter((c) => c.kind === "topic_decision" && c.happened_at && now - Date.parse(c.happened_at) <= 60 * DAY);

  // "Coming up": open consultations and dated topic events, nearest first, without duplicates
  const comingCards = cards.cards.filter(future).sort((a, b) => (a.happened_at ?? "").localeCompare(b.happened_at ?? ""));
  const comingEvents = (upcoming.ok ? upcoming.data : []).filter((e) => !comingCards.some((c) => c.ref?.["event_id"] === e.id));
  const coming = [
    ...comingCards.map((c) => ({ key: c.id, date: c.happened_at!, kind: KIND[c.kind] ?? { label: c.kind, tone: "neutral" as Tone }, title: fixMojibake(c.title), who: c.sources[0]?.publisher, href: safeHttpUrl(c.sources[0]?.url), internal: cardHref(c) })),
    ...comingEvents.map((e) => ({ key: `e${e.id}`, date: e.event_date, kind: KIND[`topic_${e.event_type}`] ?? { label: e.event_type, tone: "neutral" as Tone }, title: fixMojibake(e.title), who: e.publisher ?? undefined, href: null, internal: e.source_id ? wikiHref.document(e.source_id) : wikiHref.topic(e.topic_key) })),
  ].sort((a, b) => a.date.localeCompare(b.date));

  const past = cards.cards.filter((c) => !future(c));
  const roots = topics.ok ? topics.data.filter((t) => !t.parent && t.key !== "other") : [];

  return (
    <div data-full>
      <AreaHeader canOpenAgents={can(me, "manage_users")} area={area} canAsk={canAsk} ask={open[0] ? `What does ${fixMojibake(open[0].title)} change for Elia, and should we answer it?` : undefined} />
      <StatTiles
        stats={[
          { label: "Open consultations", value: open.length, sub: open[0]?.headline ? `next ${open[0].headline}` : "none open" },
          { label: "Closing within 7 days", value: soon.length, tone: soon.length ? "warning" : "success", sub: soon.length ? "answer before they close" : "nothing urgent" },
          { label: "Decisions, last 60 days", value: decisions.length, sub: "verified, with quotes" },
          { label: "Dates in the next 120 days", value: coming.length, sub: "consultations, deadlines, dates of effect" },
        ]}
      />
      <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_22rem]">
        <div className="min-w-0 space-y-4">
          <Panel title="Coming up" icon={CalendarClock} hint="Nearest first. Each date is quoted from its document.">
            {coming.length ? (
              <ol className="divide-y rounded-md border">
                {coming.map((c) => {
                  const days = Math.ceil((Date.parse(c.date) - now) / DAY);
                  return (
                    <li key={c.key} className="flex items-start gap-3 px-3 py-2.5 text-sm">
                      <div className="w-20 shrink-0">
                        <p className="font-semibold tabular-nums">{fmtDate(c.date).slice(0, 6)}</p>
                        <p className={days <= 7 ? "text-xs font-medium text-danger" : "text-xs text-muted-foreground"}>{days <= 0 ? "today" : days === 1 ? "tomorrow" : `in ${days} days`}</p>
                      </div>
                      <div className="min-w-0 flex-1">
                        <p className="flex flex-wrap items-center gap-2">
                          <ToneBadge tone={c.kind.tone}>{c.kind.label}</ToneBadge>
                          {c.who && <span className="text-xs text-muted-foreground">{c.who}</span>}
                        </p>
                        <p className="mt-1 leading-snug">
                          {c.internal ? (
                            <Link href={c.internal} className="hover:text-primary hover:underline">
                              {c.title}
                            </Link>
                          ) : c.href ? (
                            <a href={c.href} target="_blank" rel="noopener noreferrer" className="hover:text-primary hover:underline">
                              {c.title}
                            </a>
                          ) : (
                            c.title
                          )}
                        </p>
                      </div>
                    </li>
                  );
                })}
              </ol>
            ) : (
              <p className="text-sm text-muted-foreground">No dated item in the next 120 days.</p>
            )}
          </Panel>
          <CardsError message={cards.error} />
          <WhatChanged toolbar={<MineToggle path="/areas/regulation" params={{}} mine={mine} filter={cards.filter} />} cards={past} canAsk={canAsk} hrefOf={cardHref} title="Recently" hint="Closed consultations, decisions and publications, most important first." />
        </div>

        <div className="min-w-0 space-y-4">
          <Panel title="Topics" icon={Tags} hint="Each opens its page: timeline, documents and deadlines.">
            <ul className="space-y-1">
              {roots.map((t) => (
                <li key={t.key}>
                  <Link href={wikiHref.topic(t.key)} className="flex items-baseline gap-2 rounded px-2 py-1.5 text-sm hover:bg-accent">
                    <span className="min-w-0 flex-1 truncate">{t.name}</span>
                    <span className="shrink-0 text-xs text-muted-foreground tabular-nums">{t.documents} docs</span>
                    {t.next_event && <span className="shrink-0 text-xs text-warning tabular-nums">{fmtDate(t.next_event).slice(0, 6)}</span>}
                  </Link>
                </li>
              ))}
            </ul>
          </Panel>
          <Panel title="Regulators" icon={Landmark}>
            <ul className="space-y-1">
              {(regulators.ok ? regulators.data : []).map((e) => (
                <li key={e.id}>
                  <Link href={wikiHref.entity(e.id)} className="flex items-baseline gap-2 rounded px-2 py-1.5 text-sm hover:bg-accent">
                    <span className="font-medium">{e.name}</span>
                    <span className="min-w-0 flex-1 truncate text-xs text-muted-foreground">{e.description}</span>
                    <span className="shrink-0 text-xs text-muted-foreground tabular-nums">{e.lines} facts</span>
                  </Link>
                </li>
              ))}
            </ul>
          </Panel>
        </div>
      </div>
    </div>
  );
}
