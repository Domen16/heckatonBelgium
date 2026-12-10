/**
 * Widgets for planning and deciding: my meetings (Key Account / Stakeholder Manager), the aFRR / mFRR capacity
 * auctions with the joint-auction what-if (Product Manager), and my saved impact assessments.
 */
import Link from "next/link";
import { CalendarDays, Gavel, ListChecks, Scale, Sparkles } from "lucide-react";
import { api, toResult, unwrap } from "@/lib/api/server";
import type { AskConversationSummary } from "@/lib/api/models";
import type { CapacityData, MeetingRow } from "@/lib/api/meeting-models";
import { ToneBadge } from "@/components/tone-badge";
import { askHref } from "@/lib/areas";
import { fmtDate } from "@/lib/format";
import { numberParam } from "@/lib/domain/personas";
import { CapacityCharts } from "./capacity-charts";
import { WidgetEmpty, WidgetError, WidgetFrame, type WidgetProps } from "./widget-shell";

const eur = (n: number) =>
  Math.abs(n) >= 1e6 ? `€${(n / 1e6).toFixed(2)} M` : Math.abs(n) >= 1e3 ? `€${(n / 1e3).toFixed(0)} k` : `€${n.toFixed(0)}`;

/** Upcoming meetings first, then the latest past ones; each opens its brief, notes and follow-ups. */
export async function MeetingsWidget({ widget }: WidgetProps) {
  const r = await toResult(() => unwrap<MeetingRow[]>(api().GET("/meetings")));
  if (!r.ok) return <WidgetError widget={widget} icon={CalendarDays} message={r.message} />;
  const rows = r.data.slice(0, numberParam(widget.params, "limit", 8));
  return (
    <WidgetFrame widget={widget} icon={CalendarDays} actions={<Link href="/meetings" className="text-xs text-primary hover:underline">Plan a meeting</Link>}>
      {!rows.length ? (
        <WidgetEmpty>
          No meetings yet. <Link href="/meetings" className="text-primary hover:underline">Plan one</Link> to get a checked brief on the grid events
          that concern the company.
        </WidgetEmpty>
      ) : (
        <ul className="divide-y text-sm">
          {rows.map((m) => (
            <li key={m.id}>
              <Link href={`/meetings/${m.id}`} className="flex items-center gap-2 py-1.5 hover:text-primary">
                <span className="w-24 shrink-0 tabular-nums text-xs text-muted-foreground">{fmtDate(m.meeting_on)}</span>
                <span className="min-w-0 flex-1 truncate">
                  <span className="font-medium">{m.company}</span>
                  {m.topic && <span className="text-muted-foreground"> · {m.topic}</span>}
                </span>
                {!m.upcoming && <span className="text-xs text-muted-foreground">past</span>}
                {m.briefs > 0 ? <ToneBadge tone="success">Brief</ToneBadge> : <ToneBadge tone="neutral">No brief</ToneBadge>}
                {m.open_follow_ups > 0 && (
                  <span className="inline-flex items-center gap-0.5 text-xs text-muted-foreground" title="Open follow-ups">
                    <ListChecks className="size-3.5" aria-hidden />
                    {m.open_follow_ups}
                  </span>
                )}
              </Link>
            </li>
          ))}
        </ul>
      )}
    </WidgetFrame>
  );
}

function Stat({ label, value, note }: { label: string; value: string; note?: string }) {
  return (
    <div className="rounded-md border bg-surface px-3 py-2">
      <p className="text-xs text-muted-foreground">{label}</p>
      <p className="font-heading text-lg font-semibold tabular-nums">{value}</p>
      {note && <p className="text-xs text-muted-foreground">{note}</p>}
    </div>
  );
}

const COMBINE_Q = "I am considering combining the aFRR and mFRR capacity auctions. What would be the impact on electricity prices?";

/** The aFRR and mFRR capacity auctions (Elia ods207 / ods206): costs, prices and the joint-auction what-if. */
export async function CapacityWidget({ widget, canAsk }: WidgetProps) {
  const days = numberParam(widget.params, "days", 30);
  const r = await toResult(() => unwrap<CapacityData>(api().GET("/workspace/capacity", { params: { query: { days } } })));
  if (!r.ok) return <WidgetError widget={widget} icon={Gavel} message={r.message} />;
  const { totals: t, days: rows } = r.data;
  const first = rows[0]?.day;
  const last = rows.at(-1)?.day;
  return (
    <WidgetFrame
      widget={widget}
      icon={Gavel}
      actions={
        canAsk ? (
          <Link href={askHref(COMBINE_Q)} className="inline-flex items-center gap-1 text-xs text-primary hover:underline">
            <Sparkles className="size-3.5" aria-hidden /> Assess combining them
          </Link>
        ) : undefined
      }
    >
      {!rows.length ? (
        <WidgetEmpty>No capacity auction data yet (source: {r.data.source}).</WidgetEmpty>
      ) : (
        <div className="space-y-4">
          <div className="grid gap-2 sm:grid-cols-3">
            <Stat label={`aFRR capacity up, ${rows.length} days`} value={eur(t.afrr_cost)} note="awarded bids at their prices" />
            <Stat label={`mFRR capacity up, ${rows.length} days`} value={eur(t.mfrr_cost)} note="awarded bids at their prices" />
            <Stat
              label="One joint auction would save"
              value={`${eur(t.saving_est)}${t.saving_pct != null ? ` (${t.saving_pct.toFixed(1)}%)` : ""}`}
              note="estimate, upper bound"
            />
          </div>
          <CapacityCharts days={rows} />
          <details className="text-sm">
            <summary className="cursor-pointer text-xs text-primary">Show as a table</summary>
            <div className="mt-2 max-h-64 overflow-y-auto">
              <table className="w-full text-xs tabular-nums">
                <thead className="sticky top-0 bg-card text-left text-muted-foreground">
                  <tr>
                    <th className="py-1 font-medium">Day</th>
                    <th className="text-right font-medium">aFRR cost</th>
                    <th className="text-right font-medium">mFRR cost</th>
                    <th className="text-right font-medium">aFRR €/MW/h</th>
                    <th className="text-right font-medium">mFRR €/MW/h</th>
                    <th className="text-right font-medium">Two auctions (est.)</th>
                    <th className="text-right font-medium">Joint (est.)</th>
                  </tr>
                </thead>
                <tbody className="divide-y">
                  {rows.map((d) => (
                    <tr key={d.day}>
                      <td className="py-1">{d.day}</td>
                      <td className="text-right">{d.afrr_cost != null ? eur(d.afrr_cost) : "–"}</td>
                      <td className="text-right">{d.mfrr_cost != null ? eur(d.mfrr_cost) : "–"}</td>
                      <td className="text-right">{d.afrr_price?.toFixed(2) ?? "–"}</td>
                      <td className="text-right">{d.mfrr_price?.toFixed(2) ?? "–"}</td>
                      <td className="text-right">{d.separate_est != null ? eur(d.separate_est) : "–"}</td>
                      <td className="text-right">{d.joint_est != null ? eur(d.joint_est) : "–"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </details>
          <p className="text-xs text-muted-foreground">
            {r.data.note} Source: {r.data.source}, {first} to {last} (Brussels days).
          </p>
        </div>
      )}
    </WidgetFrame>
  );
}

/** My Ask chats that assess a product or market-design change: kept so options can be compared later. */
export async function AssessmentsWidget({ widget, canAsk }: WidgetProps) {
  if (!canAsk) {
    return (
      <WidgetFrame widget={widget} icon={Scale}>
        <WidgetEmpty>Your account cannot use Ask, so it has no assessments.</WidgetEmpty>
      </WidgetFrame>
    );
  }
  const r = await toResult(() => unwrap<AskConversationSummary[]>(api().GET("/ask/conversations", { params: { query: { brief: "impact" } } })));
  if (!r.ok) return <WidgetError widget={widget} icon={Scale} message={r.message} />;
  const rows = r.data.slice(0, numberParam(widget.params, "limit", 6));
  return (
    <WidgetFrame widget={widget} icon={Scale}>
      {!rows.length ? (
        <WidgetEmpty>
          None yet. Ask &ldquo;What if we…&rdquo; or &ldquo;I am considering…&rdquo; about a product:{" "}
          <Link href={askHref(COMBINE_Q)} className="text-primary hover:underline">for example, combining the aFRR and mFRR auctions</Link>. The answer is
          kept here.
        </WidgetEmpty>
      ) : (
        <ul className="divide-y text-sm">
          {rows.map((c) => (
            <li key={c.id}>
              <Link href={`/ask/${c.id}`} className="flex items-center gap-2 py-1.5 hover:text-primary">
                <span className="min-w-0 flex-1 truncate">{c.title}</span>
                <span className="shrink-0 text-xs text-muted-foreground">{fmtDate(c.updated_at)}</span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </WidgetFrame>
  );
}
