import Link from "next/link";
import { CalendarClock, Eye, FileText, Lightbulb, ShieldAlert, Sparkles, TrendingUp } from "lucide-react";
import type { Recommendation, Report, ReportCard, ReportRec } from "@/lib/api/models";
import { Panel } from "@/components/panel";
import { StatTiles } from "@/components/area/stat-tiles";
import { ToneBadge, type Tone } from "@/components/tone-badge";
import { fmtDate, fmtDateTime } from "@/lib/format";
import { fixMojibake } from "@/lib/text";
import { REC_STATUS_LABEL, REC_STATUS_TONE, byDepartment, firstSource, sortRecs } from "@/lib/domain/reports";
import { RecStatusControl } from "./rec-status";

const SEV_TONE: Record<string, Tone> = { major: "danger", notable: "warning", info: "neutral", high: "danger", medium: "warning", low: "neutral" };

function CardLine({ c, showArea }: { c: ReportCard; showArea?: string }) {
  const src = firstSource(c);
  return (
    <li className="py-2">
      <div className="flex flex-wrap items-baseline gap-x-2 gap-y-1">
        {c.severity && c.severity !== "info" && <ToneBadge tone={SEV_TONE[c.severity]}>{c.severity}</ToneBadge>}
        {c.new && <ToneBadge tone="info">new</ToneBadge>}
        <span className="min-w-0 flex-1 text-sm font-medium">{fixMojibake(c.title)}</span>
      </div>
      <p className="mt-0.5 text-xs text-muted-foreground">
        {showArea && <span>{showArea} · </span>}
        {c.happened_at && <span>{fmtDate(c.happened_at)}</span>}
        {src?.url && (
          <>
            {" · "}
            <a href={src.url} target="_blank" rel="noreferrer" className="underline-offset-2 hover:underline">
              {src.publisher ?? "source"}
            </a>
          </>
        )}
      </p>
    </li>
  );
}

function RecItem({ r, editable }: { r: ReportRec; editable: boolean }) {
  const now = r.current ?? null;
  const status = now?.status ?? r.status;
  return (
    <li id={r.id ? `rec-${r.id}` : undefined} className="space-y-1.5 py-3">
      <div className="flex flex-wrap items-baseline gap-2">
        <ToneBadge tone={REC_STATUS_TONE[status]}>{REC_STATUS_LABEL[status]}</ToneBadge>
        {r.new && <ToneBadge tone="info">new</ToneBadge>}
        {now && !now.supported && <ToneBadge tone="neutral">no longer supported</ToneBadge>}
        <span className="text-xs text-muted-foreground">#{r.id}</span>
      </div>
      <p className="text-sm">{r.action}</p>
      <p className="text-xs text-muted-foreground">
        From the Strategic Impact item “{fixMojibake(r.from)}” · cites {r.cards.length} verified card{r.cards.length === 1 ? "" : "s"}
        {now?.status_by && now.status_at && ` · ${REC_STATUS_LABEL[status].toLowerCase()} by ${now.status_by}, ${fmtDateTime(now.status_at)}`}
      </p>
      {editable && r.id && <RecStatusControl id={r.id} status={status} />}
    </li>
  );
}

/** One frozen edition. Recommendations show the register's status NOW next to the text the edition held. */
/** A register entry made after this edition was built, in the edition's own shape. */
function asReportRec(x: Recommendation): ReportRec {
  return {
    id: x.id, department: x.department, action: x.action, from: x.item_title, kind: x.item_kind, cards: x.card_ids,
    status: x.status, status_by: x.status_by, status_note: x.status_note, supported: x.supported, new: true,
    current: { id: x.id, status: x.status, status_by: x.status_by, status_at: x.status_at, supported: x.supported },
  };
}

export function ReportView({ report, canEdit, later = [] }: { report: Report; canEdit: boolean; later?: Recommendation[] }) {
  const c = report.content;
  const g = c.at_a_glance;
  const label = Object.fromEntries(c.areas.map((a) => [a.key, a.label]));
  const recs = sortRecs(c.recommendations.map((r) => ({ ...r, status: r.current?.status ?? r.status, supported: r.current?.supported ?? r.supported })));
  return (
    <div className="space-y-4">
      <StatTiles
        stats={[
          { label: "Verified items", value: g.verified_cards, sub: g.new_since_last != null ? `${g.new_since_last} new since edition ${g.previous_edition}` : `in ${g.areas_with_news} areas` },
          { label: "Coming up", value: g.coming_up, sub: "dated items in the next 30 days" },
          { label: "Risks / opportunities", value: `${g.risks} / ${g.opportunities}`, sub: "Strategic Impact (inferred)" },
          { label: "Open recommendations", value: g.open_recommendations, sub: "prompts for expert review" },
        ]}
      />

      <div className="grid gap-4 xl:grid-cols-2">
        <Panel title="Top developments" icon={TrendingUp} hint="Major and notable first, at most two per area. Verified facts, each with its source.">
          <ul className="divide-y">
            {c.top.map((x) => (
              <CardLine key={x.id} c={x} showArea={label[x.category] ?? x.category} />
            ))}
          </ul>
        </Panel>
        <Panel title="Coming up" icon={CalendarClock} hint="Deadlines, decisions and dates of effect in the next 30 days.">
          {c.coming_up.length ? (
            <ul className="divide-y">
              {c.coming_up.map((x) => (
                <CardLine key={x.id} c={x} showArea={label[x.category] ?? x.category} />
              ))}
            </ul>
          ) : (
            <p className="text-sm text-muted-foreground">Nothing dated in the next 30 days.</p>
          )}
        </Panel>
      </div>

      <Panel
        title="Risks and opportunities"
        icon={ShieldAlert}
        hint="From the Strategic Impact agent. Groupings and ratings are inferred by named rules; “why it may matter” is checked model text, not a fact."
        actions={
          <Link href="/strategy" className="text-xs underline-offset-2 hover:underline">
            Open Strategic impact
          </Link>
        }
      >
        {c.strategy.note && <p className="text-sm text-muted-foreground">{c.strategy.note}</p>}
        <ul className="grid gap-3 md:grid-cols-2">
          {c.strategy.items.map((i) => (
            <li key={i.id} className="rounded-md border p-3">
              <div className="mb-1 flex flex-wrap gap-1.5">
                <ToneBadge tone={i.kind === "risk" ? "danger" : "success"}>{i.kind}</ToneBadge>
                <ToneBadge tone={SEV_TONE[i.severity] ?? "neutral"}>severity {i.severity}</ToneBadge>
                <ToneBadge tone="neutral">confidence {i.confidence}</ToneBadge>
                <ToneBadge tone="neutral">{i.horizon}</ToneBadge>
              </div>
              <Link href={`/strategy/${i.id}`} className="text-sm font-medium underline-offset-2 hover:underline">
                {fixMojibake(i.title)}
              </Link>
              {i.why && <p className="mt-1 text-xs text-muted-foreground">{i.why}</p>}
            </li>
          ))}
        </ul>
      </Panel>

      <Panel
        title="Recommendations to look into"
        icon={Lightbulb}
        hint="Checked Strategic Impact actions, kept in a register. Departments are generic TSO functions (an assumption), not Elia's organisation."
      >
        {recs.length === 0 && <p className="text-sm text-muted-foreground">None in the latest Strategic Impact run.</p>}
        {byDepartment(recs).map(([dept, xs]) => (
          <section key={dept} className="mb-2">
            <h3 className="mt-2 text-xs font-semibold tracking-wide text-muted-foreground uppercase">{dept}</h3>
            <ul className="divide-y">
              {xs.map((r) => (
                <RecItem key={r.id ?? r.action} r={r} editable={canEdit} />
              ))}
            </ul>
          </section>
        ))}
        {later.length > 0 && (
          <section className="mt-3 rounded-md border border-dashed p-3">
            <h3 className="text-sm font-semibold">New since this edition</h3>
            <p className="text-xs text-muted-foreground">
              Added by a later Strategic Impact run; the next edition will list them. You can already set their status.
            </p>
            <ul className="divide-y">
              {sortRecs(later.map(asReportRec)).map((r) => (
                <RecItem key={r.id} r={r} editable={canEdit} />
              ))}
            </ul>
          </section>
        )}
        {c.no_longer_supported.length > 0 && (
          <details className="mt-3">
            <summary className="cursor-pointer text-sm text-muted-foreground">
              {c.no_longer_supported.length} from the last edition no longer supported by current evidence
            </summary>
            <ul className="divide-y">
              {c.no_longer_supported.map((r) => (
                <RecItem key={r.id ?? r.action} r={r} editable={false} />
              ))}
            </ul>
          </details>
        )}
      </Panel>

      <Panel title="By area" icon={FileText} hint="The period's verified items per area, best first (top 5 shown).">
        <div className="grid gap-4 md:grid-cols-2">
          {c.areas.map((a) => (
            <section key={a.key}>
              <h3 className="text-sm font-semibold">
                {a.label} <span className="font-normal text-muted-foreground tabular-nums">({a.count}{a.new ? `, ${a.new} new` : ""})</span>
              </h3>
              {a.note && <p className="text-xs text-muted-foreground">{a.note}</p>}
              <ul className="divide-y">
                {a.cards.map((x) => (
                  <CardLine key={x.id} c={x} />
                ))}
              </ul>
            </section>
          ))}
        </div>
      </Panel>

      <Panel title="Blind spots" icon={Eye} hint="What this report could not see: failing or stale sources, sources waiting for approval, empty areas.">
        <ul className="space-y-1 text-sm">
          {c.blind_spots.map((b, i) => (
            <li key={i}>
              <ToneBadge tone={b.kind.startsWith("source") ? "warning" : "neutral"}>{b.kind}</ToneBadge> <span className="font-medium">{b.what}</span>
              {b.detail && <span className="text-muted-foreground"> — {b.detail}</span>}
            </li>
          ))}
        </ul>
      </Panel>

      <Panel title="How to read this" icon={Sparkles}>
        <ul className="list-disc space-y-1 pl-5 text-sm text-muted-foreground">
          {c.caveats.map((x) => (
            <li key={x}>{x}</li>
          ))}
        </ul>
        <p className="mt-2 text-xs text-muted-foreground">
          Built {fmtDateTime(report.created_at)} by the Reporting agent from {report.stats.cards} verified cards; no model call, $0.
        </p>
      </Panel>
    </div>
  );
}
