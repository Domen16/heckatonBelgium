import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { Building2, CalendarDays, FileStack, ListChecks, NotebookPen, Sparkles } from "lucide-react";
import { api, can, getMe, toResult, unwrap } from "@/lib/api/server";
import type { MeetingDetail } from "@/lib/api/meeting-models";
import { BackLink } from "@/components/back-link";
import { ErrorPanel } from "@/components/error-panel";
import { Panel } from "@/components/panel";
import { fmtDate, fmtDateTime } from "@/lib/format";
import { wikiHref } from "@/lib/wiki-links";
import { AnswerView } from "../../ask/answer-view";
import { RemoveMeetingButton, WriteBriefButton } from "./brief-actions";
import { FollowUps, Notes } from "./notes";
import { OlderBrief } from "./older-brief";

export async function generateMetadata({ params }: PageProps<"/meetings/[id]">): Promise<Metadata> {
  const id = Number((await params).id);
  const r = Number.isInteger(id) ? await toResult(() => unwrap<MeetingDetail>(api().GET("/meetings/{mid}", { params: { path: { mid: id } } }))) : null;
  return { title: r?.ok ? `${r.data.company} · Meeting` : "Meeting" };
}

/** One meeting: the brief (a checked Ask answer, kept), the follow-ups and the notes. */
export default async function MeetingPage({ params }: PageProps<"/meetings/[id]">) {
  const id = Number((await params).id);
  if (!Number.isInteger(id) || id <= 0) notFound();
  const [me, r] = await Promise.all([getMe(), toResult(() => unwrap<MeetingDetail>(api().GET("/meetings/{mid}", { params: { path: { mid: id } } })))]);
  if (!r.ok) {
    if (r.status === 404) notFound();
    return <ErrorPanel title="Could not load this meeting" message={r.message} />;
  }
  const m = r.data;
  const latest = m.latest_brief;
  const older = m.briefs.slice(1);
  const followUps = m.notes.filter((n) => n.kind === "follow_up");
  const notes = m.notes.filter((n) => n.kind === "note");
  return (
    <div data-full>
      <BackLink href="/meetings">Meetings</BackLink>
      <header className="mb-5 flex flex-wrap items-start gap-3 border-b pb-4">
        <span className="grid size-12 shrink-0 place-items-center rounded-lg bg-primary/10 text-primary">
          <CalendarDays className="size-6" aria-hidden />
        </span>
        <div className="min-w-0 flex-1">
          <h1 className="font-heading text-2xl font-semibold tracking-tight">
            Meeting with <Link href={wikiHref.entity(m.company_id)} className="hover:text-primary hover:underline">{m.company}</Link>
          </h1>
          <p className="mt-0.5 text-sm text-muted-foreground">
            {fmtDate(m.meeting_on)}
            {m.topic && <> · {m.topic}</>}
            {" · "}grid day discussed: {m.event_day ? fmtDate(m.event_day) : "the day before the brief is written"}
          </p>
        </div>
        <Link href={wikiHref.entity(m.company_id)} className="inline-flex items-center gap-1.5 text-sm text-primary hover:underline">
          <Building2 className="size-4" aria-hidden /> {m.company}&rsquo;s wiki page
        </Link>
        {!m.briefs.length && <RemoveMeetingButton meetingId={m.id} />}
      </header>

      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_22rem]">
        <Panel
          title="Meeting brief"
          icon={Sparkles}
          hint="Facts are written by code from approved data, each with its source; everything else is labelled interpretation and checked by a second model. Units are linked to the company only through the reference list."
        >
          {latest?.result ? (
            <div className="space-y-4">
              <p className="text-xs text-muted-foreground">Written {fmtDateTime(latest.created_at)}</p>
              <AnswerView r={latest.result} />
            </div>
          ) : latest ? (
            <p className="text-sm">An earlier briefing exists; open it below.</p>
          ) : (
            <p className="text-sm text-muted-foreground">
              No brief yet. It explains what happened on the grid on the day you discuss, what it may mean for {m.company}, talking points and
              questions to ask.
            </p>
          )}
          {can(me, "ask") ? (
            <div className="mt-4 border-t pt-4">
              <WriteBriefButton meetingId={m.id} again={!!latest} />
            </div>
          ) : (
            <p className="mt-4 text-xs text-muted-foreground">Writing a brief needs the &lsquo;ask&rsquo; permission.</p>
          )}
        </Panel>

        <div className="space-y-6">
          <Panel title="Follow-ups" icon={ListChecks}>
            <FollowUps meetingId={m.id} items={followUps} />
          </Panel>
          <Panel title="Notes" icon={NotebookPen}>
            <Notes meetingId={m.id} items={notes} />
          </Panel>
          {older.length > 0 && (
            <Panel title="Earlier briefs" icon={FileStack} hint="Every brief is kept as it was written.">
              <ul className="flex flex-wrap gap-1">
                {older.map((b) => (
                  <li key={b.id}>
                    <OlderBrief meetingId={m.id} briefId={b.id} at={b.created_at} />
                  </li>
                ))}
              </ul>
            </Panel>
          )}
        </div>
      </div>
    </div>
  );
}
