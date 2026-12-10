"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { CalendarPlus, Loader2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { useServerAction } from "@/hooks/use-server-action";
import { planMeeting } from "./actions";

/** Plan a meeting: a tracked company, the date, a topic and the grid day to discuss. Nothing is written by a model here. */
export function PlanMeetingForm({
  companies,
  initialCompany,
  today,
}: {
  companies: { id: number; name: string }[];
  initialCompany?: number;
  today: string;
}) {
  const router = useRouter();
  const [company, setCompany] = useState(initialCompany ? String(initialCompany) : "");
  const [on, setOn] = useState(today);
  const [topic, setTopic] = useState("");
  const [eventDay, setEventDay] = useState("");
  const [pending, run] = useServerAction();
  return (
    <form
      className="grid items-end gap-3 lg:grid-cols-[minmax(12rem,1.2fr)_10rem_minmax(12rem,1.5fr)_10rem_auto]"
      onSubmit={(e) => {
        e.preventDefault();
        if (!company) return;
        run(
          () => planMeeting({ company_id: Number(company), meeting_on: on, topic: topic.trim() || null, event_day: eventDay || null }),
          { success: (m) => `Meeting with ${m.company} planned`, onSuccess: (m) => router.push(`/meetings/${m.id}`) },
        );
      }}
    >
      <div className="grid gap-1.5">
        <Label htmlFor="mt-company">Company</Label>
        <select
          id="mt-company"
          required
          value={company}
          onChange={(e) => setCompany(e.target.value)}
          className="h-9 rounded-md border bg-background px-2 text-sm"
        >
          <option value="">Choose a company…</option>
          {companies.map((c) => (
            <option key={c.id} value={c.id}>
              {c.name}
            </option>
          ))}
        </select>
      </div>
      <div className="grid gap-1.5">
        <Label htmlFor="mt-on">Meeting date</Label>
        <Input id="mt-on" type="date" required value={on} onChange={(e) => setOn(e.target.value)} />
      </div>
      <div className="grid gap-1.5">
        <Label htmlFor="mt-topic">Topic (optional)</Label>
        <Input id="mt-topic" value={topic} maxLength={200} onChange={(e) => setTopic(e.target.value)} placeholder="e.g. Monday's price spike, aFRR, tariffs" />
      </div>
      <div className="grid gap-1.5">
        <Label htmlFor="mt-day">Grid day to discuss</Label>
        <Input id="mt-day" type="date" max={today} value={eventDay} onChange={(e) => setEventDay(e.target.value)} aria-describedby="mt-day-hint" />
      </div>
      <Button type="submit" disabled={pending || !company}>
        {pending ? <Loader2 className="animate-spin" aria-hidden /> : <CalendarPlus aria-hidden />} Plan meeting
      </Button>
      <p id="mt-day-hint" className="text-xs text-muted-foreground lg:col-span-5">
        The brief explains what happened on the grid that day and what it may mean for the company. Left empty: yesterday.
      </p>
    </form>
  );
}
