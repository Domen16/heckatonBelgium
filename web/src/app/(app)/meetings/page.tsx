import type { Metadata } from "next";
import Link from "next/link";
import { CalendarClock, CalendarPlus, History, ListChecks } from "lucide-react";
import { api, toResult, unwrap } from "@/lib/api/server";
import type { CompanyRow } from "@/lib/api/models";
import type { MeetingRow } from "@/lib/api/meeting-models";
import { PageHeader } from "@/components/page-header";
import { Panel } from "@/components/panel";
import { ErrorPanel } from "@/components/error-panel";
import { ToneBadge } from "@/components/tone-badge";
import { fmtDate } from "@/lib/format";
import { PlanMeetingForm } from "./plan-form";

export const metadata: Metadata = { title: "Meetings" };

function brusselsToday(): string {
  return new Intl.DateTimeFormat("en-CA", { timeZone: "Europe/Brussels" }).format(new Date());
}

function MeetingList({ rows, empty }: { rows: MeetingRow[]; empty: string }) {
  if (!rows.length) return <p className="rounded-md border border-dashed px-3 py-4 text-center text-sm text-muted-foreground">{empty}</p>;
  return (
    <ul className="divide-y">
      {rows.map((m) => (
        <li key={m.id}>
          <Link href={`/meetings/${m.id}`} className="flex items-center gap-3 px-1 py-2.5 text-sm transition-colors hover:bg-accent">
            <span className="w-28 shrink-0 tabular-nums text-muted-foreground">{fmtDate(m.meeting_on)}</span>
            <span className="min-w-0 flex-1">
              <span className="font-medium">{m.company}</span>
              {m.topic && <span className="text-muted-foreground"> · {m.topic}</span>}
            </span>
            {m.briefs > 0 ? <ToneBadge tone="success">Brief ready</ToneBadge> : <ToneBadge tone="neutral">No brief yet</ToneBadge>}
            {m.open_follow_ups > 0 && (
              <span className="inline-flex items-center gap-1 text-xs text-muted-foreground">
                <ListChecks className="size-3.5" aria-hidden /> {m.open_follow_ups} open follow-up{m.open_follow_ups === 1 ? "" : "s"}
              </span>
            )}
          </Link>
        </li>
      ))}
    </ul>
  );
}

/** A Key Account / Stakeholder Manager's meetings: plan one, then open it for the brief, notes and follow-ups. */
export default async function MeetingsPage({ searchParams }: PageProps<"/meetings">) {
  const company = Number((await searchParams).company) || undefined;
  const [meetings, companies] = await Promise.all([
    toResult(() => unwrap<MeetingRow[]>(api().GET("/meetings"))),
    toResult(() => unwrap<CompanyRow[]>(api().GET("/companies"))),
  ]);
  const list = companies.ok
    ? companies.data.filter((c) => c.org_type === "company").sort((a, b) => a.name.localeCompare(b.name)).map((c) => ({ id: c.id, name: c.name }))
    : [];
  return (
    <div data-full>
      <PageHeader
        title="Meetings"
        description="Plan a meeting with a market party, get a checked brief on the grid events that concern them, and keep your notes and follow-ups with it."
      />
      <div className="space-y-6">
        <Panel title="Plan a meeting" icon={CalendarPlus}>
          {companies.ok ? (
            <PlanMeetingForm companies={list} initialCompany={company} today={brusselsToday()} />
          ) : (
            <ErrorPanel title="Could not load the companies" message={companies.message} />
          )}
        </Panel>
        {!meetings.ok ? (
          <ErrorPanel title="Could not load your meetings" message={meetings.message} />
        ) : (
          <div className="grid items-start gap-6 lg:grid-cols-2">
            <Panel title="Upcoming" icon={CalendarClock}>
              <MeetingList rows={meetings.data.filter((m) => m.upcoming)} empty="No upcoming meetings. Plan one above." />
            </Panel>
            <Panel title="Past" icon={History}>
              <MeetingList rows={meetings.data.filter((m) => !m.upcoming)} empty="No past meetings yet." />
            </Panel>
          </div>
        )}
      </div>
    </div>
  );
}
