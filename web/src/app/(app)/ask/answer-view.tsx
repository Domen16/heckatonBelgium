import { Clock, Coins, ShieldAlert, ShieldCheck } from "lucide-react";
import { VerifiedSentence } from "@/components/evidence/verified-sentence";
import { RemovedAudit } from "@/components/evidence/removed-audit";
import { OutlookView } from "./outlook-view";
import { AskChart } from "@/components/charts/ask-chart";
import type { ChartBlock } from "@/lib/api/live-models";
import { fmtUsd } from "@/lib/format";
import { cn } from "@/lib/utils";
import type { AskResult } from "@/lib/api/models";

/** "yes, by <model>" / "off" / "not verified (...)" from the API, as one line for the footer. */
function verifierStatus(verified: string): { ok: boolean; text: string } {
  if (verified.startsWith("yes")) return { ok: true, text: `Meaning verified by ${verified.replace(/^yes, by\s*/, "")}` };
  if (verified === "off") return { ok: false, text: "Meaning check is off" };
  return { ok: false, text: verified };
}

/** A checked answer: its sentences with evidence, what the checks removed, and what it cost. */
export function AnswerView({ r }: { r: AskResult }) {
  const v = verifierStatus(r.verified);
  const charts = (r.blocks ?? []).filter((b): b is ChartBlock => b.type === "chart");
  return (
    <div className="space-y-3">
      {charts.map((c) => (
        <AskChart key={c.id} block={c} />
      ))}
      {r.mode === "outlook" && r.sentences.length ? (
        <OutlookView sentences={r.sentences} headings={r.headings} brief={r.brief} eventDay={r.event_day} />
      ) : r.sentences.length ? (
        <div className="space-y-2 text-[0.95rem]">
          {r.sentences.map((s, i) => (
            <VerifiedSentence key={i} sentence={s} />
          ))}
        </div>
      ) : (
        <p className="text-[0.95rem]">{r.answer}</p>
      )}

      <RemovedAudit removed={r.removed} />

      <footer className="flex flex-wrap items-center gap-x-4 gap-y-1 border-t pt-2.5 text-xs text-muted-foreground">
        <span className={cn("flex items-center gap-1", v.ok ? "text-success" : "text-warning")}>
          {v.ok ? <ShieldCheck className="size-3.5" aria-hidden /> : <ShieldAlert className="size-3.5" aria-hidden />}
          {v.text}
        </span>
        <span className="flex items-center gap-1">
          <Clock className="size-3.5" aria-hidden /> {r.latency_s.toFixed(1)} s
        </span>
        <span className="flex items-center gap-1" title={`${r.tokens_in} tokens in, ${r.tokens_out} out, model ${r.model}`}>
          <Coins className="size-3.5" aria-hidden /> {fmtUsd(r.cost_usd)} · today {fmtUsd(r.spent_today_usd)} of {fmtUsd(r.daily_budget_usd)}
        </span>
      </footer>
    </div>
  );
}
