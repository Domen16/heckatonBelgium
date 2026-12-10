/**
 * Role widgets: followed companies (wiki + meeting briefing), my meeting briefings, suggested questions, briefing
 * generation and the metrics this role uses that are NOT available here.
 */
import Link from "next/link";
import { Building2, CalendarPlus, CircleHelp, FileStack, Lock, MessageSquareText, Newspaper } from "lucide-react";
import { api, toResult, unwrap } from "@/lib/api/server";
import type { CompanyRow, MeetingBriefRow } from "@/lib/api/models";
import type { MyIntel } from "@/lib/api/persona-models";
import { ToneBadge } from "@/components/tone-badge";
import { askHref } from "@/lib/areas";
import { fmtDate } from "@/lib/format";
import { AVAILABILITY, numberParam } from "@/lib/domain/personas";
import { wikiHref } from "@/lib/wiki-links";
import { BriefingPanel } from "./briefing-panel";
import { OpenBriefButton } from "./meeting-brief-button";
import { WidgetEmpty, WidgetError, WidgetFrame, type WidgetProps } from "./widget-shell";

/** The companies I follow: their wiki page, how many recent items mention them, and a meeting briefing. */
export async function CompaniesWidget({ widget, workspace }: WidgetProps) {
  const ids = workspace.profile.companies;
  const [companies, intel] = await Promise.all([
    toResult(() => unwrap<CompanyRow[]>(api().GET("/companies"))),
    toResult(() => unwrap<MyIntel>(api().GET("/me/intel", { params: { query: { limit: 100, category: "companies,financial,news,regulatory" } } }))),
  ]);
  if (!companies.ok) return <WidgetError widget={widget} icon={Building2} message={companies.message} />;
  const names = new Map(companies.data.map((c) => [c.id, c]));
  const mentions = new Map<number, number>();
  for (const c of intel.ok ? intel.data.cards : []) {
    for (const id of c.tags.companies) mentions.set(Number(id), (mentions.get(Number(id)) ?? 0) + 1);
  }
  return (
    <WidgetFrame widget={widget} icon={Building2} actions={<Link href="/settings/profile" className="text-xs text-primary hover:underline">Change</Link>}>
      {!ids.length ? (
        <WidgetEmpty>
          You follow no companies yet. <Link href="/settings/profile" className="text-primary hover:underline">Choose some</Link>.
        </WidgetEmpty>
      ) : (
        <ul className="divide-y">
          {ids.map((id) => {
            const c = names.get(id);
            const n = mentions.get(id) ?? 0;
            return (
              <li key={id} className="flex items-center gap-2 py-1.5 text-sm">
                <Link href={wikiHref.entity(id)} className="min-w-0 flex-1 truncate font-medium hover:text-primary hover:underline">
                  {c?.name ?? `Company ${id}`}
                </Link>
                {c && <span className="text-xs text-muted-foreground">{c.kind}</span>}
                <span className="w-20 text-right text-xs text-muted-foreground tabular-nums">{n ? `${n} recent item${n === 1 ? "" : "s"}` : "quiet"}</span>
                <Link href={`/meetings?company=${id}`} className="inline-flex h-6 items-center gap-1 rounded-md border px-2 text-xs hover:bg-accent" aria-label={`Plan a meeting with ${c?.name ?? `company ${id}`}`}>
                  <CalendarPlus className="size-3" aria-hidden /> Meeting
                </Link>
              </li>
            );
          })}
        </ul>
      )}
      <p className="mt-2 text-xs text-muted-foreground">Each name opens its wiki page: profile, positions, timeline and knowledge-graph relationships.</p>
    </WidgetFrame>
  );
}

/** My earlier pre-meeting briefings. */
export async function MeetingBriefsWidget({ widget }: WidgetProps) {
  const r = await toResult(() => unwrap<MeetingBriefRow[]>(api().GET("/meeting-briefs")));
  if (!r.ok) return <WidgetError widget={widget} icon={FileStack} message={r.message} />;
  const rows = r.data.slice(0, numberParam(widget.params, "limit", 5));
  return (
    <WidgetFrame widget={widget} icon={FileStack}>
      {!rows.length ? (
        <WidgetEmpty>No briefings yet. Use &ldquo;Brief&rdquo; next to a followed company.</WidgetEmpty>
      ) : (
        <ul className="divide-y text-sm">
          {rows.map((b) => (
            <li key={b.id} className="flex items-center gap-2 py-1.5">
              <OpenBriefButton id={b.id} label={`${b.company ?? "Company"}${b.topic ? `: ${b.topic}` : ""}`} />
              <span className="shrink-0 text-xs text-muted-foreground">{fmtDate(b.created_at)}</span>
            </li>
          ))}
        </ul>
      )}
    </WidgetFrame>
  );
}

/** Questions for this role. They open in Ask, filled in; nothing is sent until the user presses Ask. */
export function QuestionsWidget({ widget, workspace, canAsk }: WidgetProps) {
  const qs = workspace.suggested_questions ?? [];
  return (
    <WidgetFrame widget={widget} icon={MessageSquareText}>
      {!canAsk ? (
        <WidgetEmpty>Your account cannot use Ask (the &lsquo;ask&rsquo; permission comes from your access role, not your persona).</WidgetEmpty>
      ) : (
        <ul className="space-y-1.5">
          {qs.map((q) => (
            <li key={q}>
              <Link href={askHref(q)} className="flex items-start gap-2 rounded-md border bg-surface px-2.5 py-2 text-sm transition-colors hover:border-primary/50 hover:bg-accent">
                <CircleHelp className="mt-0.5 size-4 shrink-0 text-primary" aria-hidden />
                <span>{q}</span>
              </Link>
            </li>
          ))}
        </ul>
      )}
      <p className="mt-2 text-xs text-muted-foreground">Answers cite approved sources sentence by sentence; a checker removes unsupported lines.</p>
    </WidgetFrame>
  );
}

/** Generate one of my persona's briefing templates ($0, deterministic). */
export function BriefingWidget({ widget, workspace }: WidgetProps) {
  return (
    <WidgetFrame widget={widget} icon={Newspaper}>
      <BriefingPanel templates={workspace.briefings ?? []} frequency={workspace.profile.briefing_frequency} />
    </WidgetFrame>
  );
}

/** What this role would use but cannot have here: internal systems, or public data we do not track yet. */
export function UnavailableWidget({ widget, workspace }: WidgetProps) {
  const ms = workspace.unavailable ?? [];
  return (
    <WidgetFrame widget={widget} icon={Lock}>
      {!ms.length ? (
        <WidgetEmpty>Everything this role uses is available.</WidgetEmpty>
      ) : (
        <ul className="divide-y text-sm">
          {ms.map((m) => (
            <li key={m.id} className="py-1.5">
              <div className="flex items-center gap-2">
                <span className="min-w-0 flex-1">{m.label}</span>
                <ToneBadge tone={AVAILABILITY[m.availability].tone}>{AVAILABILITY[m.availability].label}</ToneBadge>
              </div>
              <p className="mt-0.5 text-xs text-muted-foreground">{m.note ?? `${m.source}. ${m.availability_text ?? ""}`}</p>
            </li>
          ))}
        </ul>
      )}
      <p className="mt-2 text-xs text-muted-foreground">
        market-radar has no access to Elia&apos;s EMS, SCADA, SharePoint or other operational systems, and never controls the grid.
      </p>
    </WidgetFrame>
  );
}
