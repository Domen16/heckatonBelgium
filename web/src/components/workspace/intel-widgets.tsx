/**
 * Intelligence widgets: the personalised feed (ranked by agent/agent/relevance.py, with reasons), my alerts, context
 * documents per topic, open consultations, Strategic Impact items and the stakeholder matrix.
 */
import Link from "next/link";
import { Bell, BookOpen, Cpu, ExternalLink, Scale, Sparkles, Target, Users, Radar } from "lucide-react";
import { api, toResult, unwrap } from "@/lib/api/server";
import type { ConsultationRow, FeedItem, TopicDocument } from "@/lib/api/models";
import type { MyIntel, RankedCard } from "@/lib/api/persona-models";
import type { StrategyItems } from "@/lib/domain/strategy";
import { SeverityBadge } from "@/components/severity-badge";
import { ToneBadge } from "@/components/tone-badge";
import { askHref } from "@/lib/areas";
import { fixMojibake } from "@/lib/text";
import { fmtDate, fmtShortDate } from "@/lib/format";
import { safeHttpUrl } from "@/lib/url";
import { FACTOR_LABEL, LEVEL, numberParam, stringList } from "@/lib/domain/personas";
import { wikiHref } from "@/lib/wiki-links";
import { WidgetEmpty, WidgetError, WidgetFrame, type WidgetProps } from "./widget-shell";

const CATEGORY_LABEL: Record<string, string> = {
  market: "Market", outages: "Outages", gridmix: "Generation & demand", regulatory: "Regulation", companies: "Companies",
  technology: "Technology", geopolitics: "Geopolitics", news: "News", financial: "Financial", infrastructure: "Procurement",
};

function RankedItem({ c, canAsk }: { c: RankedCard; canAsk: boolean }) {
  const lv = LEVEL[c.relevance.level];
  const src = c.sources[0];
  const u = safeHttpUrl(src?.url);
  return (
    <li className="py-2.5">
      <div className="flex flex-wrap items-center gap-1.5">
        <ToneBadge tone={lv.tone}>{lv.label}</ToneBadge>
        <span className="text-xs text-muted-foreground">{CATEGORY_LABEL[c.category] ?? c.category}</span>
        {c.severity !== "info" && <SeverityBadge severity={c.severity} />}
        {c.status !== "verified" && <ToneBadge tone="warning">{c.status}</ToneBadge>}
        {c.happened_at && <span className="ml-auto text-xs text-muted-foreground">{fmtDate(c.happened_at)}</span>}
      </div>
      <p className="mt-1 text-sm leading-snug font-medium">
        {fixMojibake(c.title)}
        {c.headline && <span className="ml-1.5 font-semibold text-primary">{c.headline}</span>}
      </p>
      <p className="mt-0.5 text-xs text-foreground/80">
        <span className="font-medium">Why for you: </span>
        {c.relevance.why}
      </p>
      <details className="group mt-1 text-xs">
        <summary className="cursor-pointer text-muted-foreground select-none hover:text-foreground">
          All reasons · score {c.relevance.score.toFixed(2)}
        </summary>
        <ul className="mt-1 space-y-0.5 pl-1">
          {c.relevance.reasons.map((r, i) => (
            <li key={i} className="flex gap-1.5">
              <span className={r.effect === "+" ? "text-success" : "text-danger"} aria-label={r.effect === "+" ? "raises" : "lowers"}>
                {r.effect === "+" ? "▲" : "▼"}
              </span>
              <span className="w-24 shrink-0 text-muted-foreground">{FACTOR_LABEL[r.factor] ?? r.factor}</span>
              <span>{r.text}</span>
            </li>
          ))}
        </ul>
      </details>
      <div className="mt-1 flex flex-wrap items-center gap-x-3 text-xs">
        {src &&
          (u ? (
            <a href={u} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 text-muted-foreground hover:text-primary">
              {src.publisher} <ExternalLink className="size-3" aria-hidden />
            </a>
          ) : (
            <span className="text-muted-foreground">{src.publisher}</span>
          ))}
        {canAsk && c.ask_prompt && (
          <Link href={askHref(c.ask_prompt)} className="ml-auto inline-flex items-center gap-1 text-primary hover:underline">
            <Sparkles className="size-3" aria-hidden /> Ask
          </Link>
        )}
      </div>
    </li>
  );
}

async function loadIntel(limit: number, category?: string) {
  return toResult(() => unwrap<MyIntel>(api().GET("/me/intel", { params: { query: { limit, category } } })));
}

/** Events ranked for me, each saying why (role, products, countries, companies, technologies, topics, quality). */
export async function IntelWidget({ widget, canAsk }: WidgetProps) {
  const cats = stringList(widget.params, "categories");
  const r = await loadIntel(numberParam(widget.params, "limit", 8), cats.length ? cats.join(",") : undefined);
  if (!r.ok) return <WidgetError widget={widget} icon={Radar} message={r.message} />;
  return (
    <WidgetFrame widget={widget} icon={Radar}>
      {!r.data.cards.length ? (
        <WidgetEmpty>Nothing matches your profile yet. Add products, topics or companies in your preferences.</WidgetEmpty>
      ) : (
        <>
          <ul className="divide-y">
            {r.data.cards.slice(0, 5).map((c) => <RankedItem key={c.id} c={c} canAsk={canAsk} />)}
          </ul>
          {r.data.cards.length > 5 && (
            <details className="mt-1 border-t pt-2">
              <summary className="cursor-pointer text-sm text-primary hover:underline">Show {r.data.cards.length - 5} more</summary>
              <ul className="divide-y">
                {r.data.cards.slice(5).map((c) => <RankedItem key={c.id} c={c} canAsk={canAsk} />)}
              </ul>
            </details>
          )}
        </>
      )}
      {r.data.method && <p className="mt-2 text-[0.7rem] text-muted-foreground">How it is ranked: {r.data.method}</p>}
    </WidgetFrame>
  );
}

/** Technology developments, ranked for me (same engine, technology cards only). */
export async function TechnologyWidget({ widget, canAsk }: WidgetProps) {
  const r = await loadIntel(numberParam(widget.params, "limit", 6), "technology");
  if (!r.ok) return <WidgetError widget={widget} icon={Cpu} message={r.message} />;
  return (
    <WidgetFrame widget={widget} icon={Cpu} actions={<Link href="/areas/technology" className="text-xs text-primary hover:underline">All technology</Link>}>
      {!r.data.cards.length ? (
        <WidgetEmpty>No technology signals match your profile.</WidgetEmpty>
      ) : (
        <ul className="divide-y">{r.data.cards.map((c) => <RankedItem key={c.id} c={c} canAsk={canAsk} />)}</ul>
      )}
    </WidgetFrame>
  );
}

/** Unread notifications from my watches (the alert preferences I chose at onboarding feed these). */
export async function AlertsWidget({ widget }: WidgetProps) {
  const r = await toResult(() => unwrap<FeedItem[]>(api().GET("/feed", { params: { query: { unread: true, limit: numberParam(widget.params, "limit", 6) } } })));
  if (!r.ok) return <WidgetError widget={widget} icon={Bell} message={r.message} />;
  return (
    <WidgetFrame widget={widget} icon={Bell} actions={<Link href="/feed" className="text-xs text-primary hover:underline">Feed</Link>}>
      {!r.data.length ? (
        <WidgetEmpty>
          No unread alerts. <Link href="/watches" className="text-primary hover:underline">Your watches</Link> decide what arrives here.
        </WidgetEmpty>
      ) : (
        <ul className="divide-y">
          {r.data.map((n) => (
            <li key={n.id} className="py-2">
              <div className="flex items-center gap-2">
                <SeverityBadge severity={n.severity} />
                <span className="text-xs text-muted-foreground">{n.watch_name}</span>
                <span className="ml-auto text-xs text-muted-foreground">{fmtShortDate(n.happened_from)}</span>
              </div>
              <Link href={wikiHref.alert(n.change_id)} className="mt-0.5 line-clamp-2 text-sm hover:text-primary hover:underline">
                {fixMojibake(n.summary)}
              </Link>
            </li>
          ))}
        </ul>
      )}
    </WidgetFrame>
  );
}

/** The newest approved documents on the chosen topics (e.g. IGCC / PICASSO / MARI context under aFRR, mFRR, balancing). */
export async function TopicDocsWidget({ widget }: WidgetProps) {
  const topics = stringList(widget.params, "topics");
  const limit = numberParam(widget.params, "limit", 6);
  const rs = await Promise.all(
    topics.map((key) => toResult(() => unwrap<TopicDocument[]>(api().GET("/topics/{key}/documents", { params: { path: { key }, query: { limit: 20 } } })))),
  );
  const fail = rs.find((r) => !r.ok);
  if (fail && !fail.ok && rs.every((r) => !r.ok)) return <WidgetError widget={widget} icon={BookOpen} message={fail.message} />;
  const seen = new Set<number>();
  const docs = rs
    .flatMap((r) => (r.ok ? r.data : []))
    .filter((d) => (seen.has(d.source_id) ? false : (seen.add(d.source_id), true)))
    .sort((a, b) => (b.published_at ?? "").localeCompare(a.published_at ?? ""))
    .slice(0, limit);
  return (
    <WidgetFrame
      widget={widget}
      icon={BookOpen}
      actions={
        <span className="flex gap-2 text-xs">
          {topics.map((t) => (
            <Link key={t} href={wikiHref.topic(t)} className="text-primary hover:underline">{t}</Link>
          ))}
        </span>
      }
    >
      {!docs.length ? (
        <WidgetEmpty>No documents on these topics yet.</WidgetEmpty>
      ) : (
        <ul className="divide-y text-sm">
          {docs.map((d) => (
            <li key={d.source_id} className="py-1.5">
              <Link href={wikiHref.document(d.source_id)} className="line-clamp-2 hover:text-primary hover:underline">{fixMojibake(d.title ?? d.url)}</Link>
              <p className="text-xs text-muted-foreground">{d.publisher}{d.published_at ? ` · ${fmtDate(d.published_at)}` : ""}</p>
            </li>
          ))}
        </ul>
      )}
    </WidgetFrame>
  );
}

/** Open consultations, nearest deadline first (CREG, ACER). */
export async function ConsultationsWidget({ widget }: WidgetProps) {
  const r = await toResult(() =>
    unwrap<{ consultations: ConsultationRow[] }>(api().GET("/consultations", { params: { query: { status: "open", limit: numberParam(widget.params, "limit", 6) } } })),
  );
  if (!r.ok) return <WidgetError widget={widget} icon={Scale} message={r.message} />;
  const rows = r.data.consultations;
  return (
    <WidgetFrame widget={widget} icon={Scale} actions={<Link href="/areas/regulation" className="text-xs text-primary hover:underline">Regulation</Link>}>
      {!rows.length ? (
        <WidgetEmpty>No open consultations right now.</WidgetEmpty>
      ) : (
        <ul className="divide-y text-sm">
          {rows.map((c) => {
            const u = safeHttpUrl(c.url);
            return (
              <li key={c.id} className="flex items-baseline gap-2 py-1.5">
                <span className="w-12 shrink-0 text-xs font-semibold">{c.publisher}</span>
                {u ? (
                  <a href={u} target="_blank" rel="noopener noreferrer" className="min-w-0 flex-1 line-clamp-2 hover:text-primary hover:underline">{fixMojibake(c.title)}</a>
                ) : (
                  <span className="min-w-0 flex-1 line-clamp-2">{fixMojibake(c.title)}</span>
                )}
                {c.days_left !== null && c.days_left !== undefined && (
                  <ToneBadge tone={c.days_left <= 7 ? "danger" : c.days_left <= 14 ? "warning" : "neutral"}>{c.days_left} d left</ToneBadge>
                )}
              </li>
            );
          })}
        </ul>
      )}
    </WidgetFrame>
  );
}

/** Strategic Impact items (the Strategic Impact agent; each item labels facts vs inferences on its own page). */
export async function StrategyWidget({ widget }: WidgetProps) {
  const r = await toResult(() => unwrap<StrategyItems>(api().GET("/strategy/items", { params: { query: { limit: numberParam(widget.params, "limit", 5) } } })));
  if (!r.ok) return <WidgetError widget={widget} icon={Target} message={r.message} />;
  return (
    <WidgetFrame widget={widget} icon={Target} actions={<Link href="/strategy" className="text-xs text-primary hover:underline">Strategic impact</Link>}>
      {!r.data.items.length ? (
        <WidgetEmpty>No strategy run yet.</WidgetEmpty>
      ) : (
        <ul className="divide-y text-sm">
          {r.data.items.map((s) => (
            <li key={s.id} className="flex items-baseline gap-2 py-1.5">
              <ToneBadge tone={s.kind === "risk" ? "danger" : s.kind === "opportunity" ? "success" : "info"}>{s.kind}</ToneBadge>
              <Link href={`/strategy/${s.id}`} className="min-w-0 flex-1 line-clamp-2 hover:text-primary hover:underline">{s.title}</Link>
              <span className="shrink-0 text-xs text-muted-foreground">{s.severity}</span>
            </li>
          ))}
        </ul>
      )}
    </WidgetFrame>
  );
}

interface MatrixCell { company_id: number; company: string; topic: string; stance: string; counts: Record<string, number> }
interface MatrixResult { cells: MatrixCell[]; positions: number }

const STANCE_TONE: Record<string, "success" | "info" | "warning" | "danger" | "neutral"> = {
  supports: "success", asks_for: "info", concerned: "warning", opposes: "danger", neutral: "neutral",
};

/** Verified stakeholder positions (the consultation matrix), my followed companies first. */
export async function StakeholdersWidget({ widget, workspace }: WidgetProps) {
  const r = await toResult(() => unwrap<MatrixResult>(api().GET("/positions/matrix", { params: { query: { include_neutral: false } } })));
  if (!r.ok) return <WidgetError widget={widget} icon={Users} message={r.message} />;
  const mine = new Set(workspace.profile.companies);
  const cells = [...r.data.cells]
    .sort((a, b) => Number(mine.has(b.company_id)) - Number(mine.has(a.company_id)) || a.company.localeCompare(b.company))
    .slice(0, numberParam(widget.params, "limit", 12));
  return (
    <WidgetFrame widget={widget} icon={Users} actions={<Link href="/wiki?tab=stakeholders" className="text-xs text-primary hover:underline">Full matrix</Link>}>
      {!cells.length ? (
        <WidgetEmpty>No verified positions yet.</WidgetEmpty>
      ) : (
        <div className="@container">
          <ul className="grid gap-x-4 @xl:grid-cols-2">
          {cells.map((c) => (
            <li key={`${c.company_id}-${c.topic}`} className="flex items-center gap-2 border-b py-1.5 text-sm">
              <Link href={wikiHref.entity(c.company_id)} className={`min-w-0 truncate hover:text-primary hover:underline ${mine.has(c.company_id) ? "font-semibold" : ""}`}>{c.company}</Link>
              <span className="min-w-0 flex-1 truncate text-xs text-muted-foreground">{c.topic}</span>
              <ToneBadge tone={STANCE_TONE[c.stance] ?? "neutral"}>{c.stance.replace("_", " ")}</ToneBadge>
            </li>
          ))}
        </ul>
        </div>
      )}
      <p className="mt-2 text-xs text-muted-foreground">Bold: companies you follow. Each stance rests on quoted, verified positions.</p>
    </WidgetFrame>
  );
}
