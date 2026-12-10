import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { BriefcaseBusiness, ExternalLink, Gauge, GitBranch, Lightbulb, Link2, Network, Scale, ScrollText, Sparkles } from "lucide-react";
import { api, can, getMe, toResult, unwrap } from "@/lib/api/server";
import { BackLink } from "@/components/back-link";
import { Panel } from "@/components/panel";
import { ErrorPanel } from "@/components/error-panel";
import { SeverityBadge } from "@/components/severity-badge";
import { ToneBadge } from "@/components/tone-badge";
import { askHref } from "@/lib/areas";
import { fmtDate } from "@/lib/format";
import { fixMojibake } from "@/lib/text";
import { safeHttpUrl } from "@/lib/url";
import { wikiHref } from "@/lib/wiki-links";
import { CATEGORY, KIND, PATTERN, evidenceAnchor, type StrategyItemDetail } from "@/lib/domain/strategy";
import type { RecommendationsResponse } from "@/lib/api/models";
import { REC_STATUS_LABEL, REC_STATUS_TONE, recKey } from "@/lib/domain/reports";
import { CitedText, LevelBadges, StatusLabel } from "../parts";

export const metadata: Metadata = { title: "Strategic item" };

export default async function StrategyItemPage({ params }: PageProps<"/strategy/[id]">) {
  const { id } = await params;
  const n = Number(id);
  if (!Number.isInteger(n)) notFound();
  const [me, r, recs] = await Promise.all([
    getMe(),
    toResult(() => unwrap<StrategyItemDetail>(api().GET("/strategy/items/{iid}", { params: { path: { iid: n } } }))),
    toResult(() => unwrap<RecommendationsResponse>(api().GET("/recommendations"))),
  ]);
  // each suggestion's entry in the Reporting agent's register (status, who acted), matched on function + text
  const reg = new Map(recs.ok ? recs.data.recommendations.map((x) => [recKey(x.department, x.action), x]) : []);
  if (!r.ok) {
    if (r.status === 404) notFound();
    return <ErrorPanel title="Could not load this item" message={r.message} />;
  }
  const it = r.data;
  const order = it.evidence.map((e) => e.id);
  const L = it.labels;
  return (
    <article data-full className="space-y-4">
      <BackLink href="/strategy">Strategic impact</BackLink>
      <header>
        <div className="flex flex-wrap items-center gap-1.5">
          <LevelBadges item={it} />
          <ToneBadge tone="neutral">{PATTERN[it.pattern] ?? it.pattern}</ToneBadge>
        </div>
        <h1 className="mt-2 font-heading text-2xl font-semibold tracking-tight">{fixMojibake(it.title)}</h1>
        <p className="mt-1 text-sm text-muted-foreground">
          {it.evidence.length} verified cards, {fmtDate(it.first_seen)} to {fmtDate(it.last_seen)}
          {can(me, "ask") && (
            <>
              {" · "}
              <Link href={askHref(`What could this mean for Elia: ${fixMojibake(it.title)}?`)} className="inline-flex items-center gap-1 text-brand-strong hover:underline">
                <Sparkles className="size-3.5" aria-hidden /> Ask about this
              </Link>
            </>
          )}
        </p>
      </header>

      <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_24rem]">
        <div className="min-w-0 space-y-4">
          <Panel title="What happened" icon={ScrollText} actions={<StatusLabel status="verified" labels={L} />}>
            <p className="text-sm">{fixMojibake(it.summary)}</p>
          </Panel>

          <Panel title="Why it may matter to Elia" icon={Lightbulb} actions={<StatusLabel status="prediction" labels={L} />}
                 hint={it.why ? `Written by ${it.narrative_model}; it cites the cards below, adds no numbers and uses cautious words.` : undefined}>
            {it.why ? (
              <div className="space-y-3 text-sm">
                <p><CitedText text={it.why} order={order} /></p>
                {it.next && (
                  <p><span className="mr-1.5 text-xs font-semibold text-muted-foreground uppercase">What could happen next</span><CitedText text={it.next} order={order} /></p>
                )}
              </div>
            ) : (
              <p className="text-sm text-muted-foreground">No checked interpretation for this item: only the top items get one, and a text that fails a check is not shown. The facts and rules below still apply.</p>
            )}
          </Panel>

          {!!it.consider?.length && (
            <Panel title="What to look into" icon={BriefcaseBusiness}
                   actions={<span className="flex gap-1"><StatusLabel status="prediction" labels={L} /><StatusLabel status="assumption" labels={L} /></span>}
                   hint="Suggestions for expert review, per generic TSO function. The badge is its status in the weekly report's recommendation list.">
              <ul className="space-y-2 text-sm">
                {it.consider.map((c, i) => (
                  <li key={i}>
                    <span className="font-semibold">{c.department}:</span> <CitedText text={c.action} order={order} />
                    {(() => {
                      const x = reg.get(recKey(c.department, c.action));
                      return x ? (
                        <Link href={`/reports#rec-${x.id}`} className="ml-1.5 inline-flex align-middle" title="Open in the weekly report to change its status">
                          <ToneBadge tone={REC_STATUS_TONE[x.status]}>{REC_STATUS_LABEL[x.status]}</ToneBadge>
                        </Link>
                      ) : null;
                    })()}
                  </li>
                ))}
              </ul>
            </Panel>
          )}

          <Panel title="Evidence and sources" icon={Link2} actions={<StatusLabel status="verified" labels={L} />}
                 hint="Each card was found and checked by one of the agents; numbers in the text above refer to this list.">
            <ol className="space-y-3">
              {it.evidence.map((e, i) => (
                <li key={e.id} id={evidenceAnchor(e.id)} className="scroll-mt-24 rounded-md border p-3 target:border-primary target:bg-accent">
                  <div className="flex flex-wrap items-center gap-1.5 text-xs">
                    <span className="font-semibold">[{i + 1}]</span>
                    <SeverityBadge severity={e.severity} />
                    <ToneBadge tone="neutral">{CATEGORY[e.category] ?? e.category}</ToneBadge>
                    {e.headline && <span className="font-semibold">{fixMojibake(e.headline)}</span>}
                    <span className="ml-auto text-muted-foreground">{fmtDate(e.happened_at)}</span>
                  </div>
                  <p className="mt-1 text-sm font-medium">{fixMojibake(e.title)}</p>
                  {e.text && <p className="mt-0.5 line-clamp-3 text-sm text-muted-foreground">{fixMojibake(e.text)}</p>}
                  <div className="mt-1.5 flex flex-wrap gap-x-3 gap-y-1 text-xs">
                    {e.sources.map((s, k) => {
                      const u = safeHttpUrl(s.url);
                      const label = `${s.publisher}${s.published_at ? ` · ${fmtDate(s.published_at)}` : ""}`;
                      return u ? (
                        <a key={k} href={u} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 text-muted-foreground hover:text-primary">
                          {label} <ExternalLink className="size-3" aria-hidden />
                        </a>
                      ) : <span key={k} className="text-muted-foreground">{label}</span>;
                    })}
                    {e.topics.map((t) => (
                      <Link key={t} href={wikiHref.topic(t)} className="text-brand-strong hover:underline" title={e.topics_by_keyword ? "topic matched by keyword (inferred)" : "topic tagged by the agent"}>
                        #{t}{e.topics_by_keyword ? "*" : ""}
                      </Link>
                    ))}
                  </div>
                </li>
              ))}
            </ol>
          </Panel>
        </div>

        <div className="space-y-4">
          <Panel title="Business impact" icon={Gauge} actions={<StatusLabel status="inferred" labels={L} />} hint="Areas touched and the rules that fired.">
            <ul className="space-y-2 text-sm">
              {it.areas.map((a) => (
                <li key={a.key}>
                  <Link href={`/strategy?area=${a.key}`} className="font-semibold hover:underline">{a.name}</Link>
                  <ul className="mt-0.5 list-disc pl-5 text-xs text-muted-foreground">
                    {a.rules.map((r) => <li key={r}>{r}</li>)}
                  </ul>
                </li>
              ))}
            </ul>
            <p className="mt-3 text-xs text-muted-foreground">Functions concerned (assumption): {it.departments.join(", ")}</p>
          </Panel>

          <Panel title="How it was rated" icon={Scale} actions={<StatusLabel status="inferred" labels={L} />}>
            <dl className="space-y-2 text-xs">
              <div>
                <dt className="font-semibold">{KIND[it.kind].label}: signals found</dt>
                <dd className="text-muted-foreground">
                  Risk: {it.rationale.kind?.risk_signals.length ? it.rationale.kind.risk_signals.join("; ") : "none"}.<br />
                  Opportunity: {it.rationale.kind?.opportunity_signals.length ? it.rationale.kind.opportunity_signals.join("; ") : "none"}.
                </dd>
              </div>
              <div><dt className="font-semibold">Severity {it.severity}</dt><dd className="text-muted-foreground">{it.rationale.severity?.join("; ")}</dd></div>
              <div><dt className="font-semibold">Confidence {it.confidence}</dt><dd className="text-muted-foreground">{it.rationale.confidence}</dd></div>
              <div><dt className="font-semibold">Horizon {it.horizon}</dt><dd className="text-muted-foreground">{it.rationale.horizon}</dd></div>
            </dl>
          </Panel>

          {!!it.links.length && (
            <Panel title="Why these signals belong together" icon={GitBranch} actions={<StatusLabel status="inferred" labels={L} />}>
              <ul className="space-y-1.5 text-xs text-muted-foreground">
                {it.links.map((l, i) => (
                  <li key={i}>
                    <span className="font-semibold text-foreground">{l.type.replace(/_/g, " ")}: {String(l.value)}</span>
                    {l.publishers != null && ` (${l.cards} cards, ${l.categories} agents, ${l.publishers} publishers)`}. {l.why}.
                  </li>
                ))}
              </ul>
            </Panel>
          )}

          <Panel title="Knowledge graph" icon={Network} actions={<StatusLabel status="verified" labels={L} />}
                 hint="Confirmed and verified facts from the Knowledge Graph about the organisations involved, each with its quote and source.">
            {it.organisations.length ? (
              <>
                <p className="flex flex-wrap gap-1.5 text-sm">
                  {it.organisations.map((o) => (
                    <span key={o.id} className="inline-flex gap-1">
                      <Link href={wikiHref.entity(o.id)} className="font-semibold hover:underline">{o.name}</Link>
                      <Link href={`/graph?entity=${encodeURIComponent(o.name)}`} className="text-xs text-brand-strong hover:underline">(graph)</Link>
                    </span>
                  ))}
                </p>
                <ul className="mt-2 space-y-2 text-xs">
                  {it.graph.map((g) => (
                    <li key={g.id}>
                      <Link href={wikiHref.entity(g.subject_id)} className="font-semibold hover:underline">{g.subject}</Link>{" "}
                      <span className="text-muted-foreground" title={`${g.relation_type} · ${g.status}`}>{g.predicate.replace(/_/g, " ")}</span>{" "}
                      <Link href={wikiHref.entity(g.object_id)} className="font-semibold hover:underline">{g.object}</Link>
                      {g.quote && <span className="block text-muted-foreground italic">“{fixMojibake(g.quote).slice(0, 180)}”</span>}
                      <span className="text-muted-foreground">{g.publisher} · {fmtDate(g.published_at)}</span>
                    </li>
                  ))}
                  {!it.graph.length && <li className="text-muted-foreground">No verified facts linking these organisations yet.</li>}
                </ul>
              </>
            ) : (
              <p className="text-sm text-muted-foreground">
                The cards name no tracked organisation.{" "}
                {it.topics.map((t) => <Link key={t} href={wikiHref.topic(t)} className="mr-1.5 text-brand-strong hover:underline">#{t}</Link>)}
              </p>
            )}
          </Panel>

          {!!it.related.length && (
            <Panel title="Related items" icon={Link2} hint="Same topic or organisation in this run.">
              <ul className="space-y-1 text-sm">
                {it.related.map((x) => (
                  <li key={x.id}>
                    <ToneBadge tone={KIND[x.kind].tone}>{KIND[x.kind].label}</ToneBadge>{" "}
                    <Link href={`/strategy/${x.id}`} className="hover:underline">{fixMojibake(x.title)}</Link>
                  </li>
                ))}
              </ul>
            </Panel>
          )}
        </div>
      </div>
    </article>
  );
}

