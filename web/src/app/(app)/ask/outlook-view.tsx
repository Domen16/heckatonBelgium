import { BookMarked, CircleHelp, Lightbulb, ListChecks, MessageCircleQuestion, ShieldAlert, TriangleAlert } from "lucide-react";
import { VerifiedSentence } from "@/components/evidence/verified-sentence";
import { SourceChip } from "@/components/evidence/source-chip";
import { VerdictMark } from "@/components/evidence/verdict-mark";
import { chipFromCitation, markForSentence, stripCitations } from "@/lib/domain/evidence";
import { cn } from "@/lib/utils";
import type { Sentence } from "@/lib/api/models";

const LIKELIHOOD: Record<string, string> = {
  high: "bg-danger-soft text-danger border-danger/30",
  medium: "bg-warning-soft text-warning border-warning/30",
  low: "bg-success-soft text-success border-success/30",
};

/** "risk | likelihood high | why | watch [claim:1]" -> its four cells, without the citation tags. */
function riskCells(text: string): [string, string, string, string] {
  const c = stripCitations(text).replace(/\.$/, "").split(" | ").map((x) => x.trim());
  return [c[0] ?? "", (c[1] ?? "").replace(/^likelihood\s+/i, ""), c[2] ?? "", c[3] ?? ""];
}

function Heading({ icon: Icon, children, note }: { icon: typeof Lightbulb; children: React.ReactNode; note?: string }) {
  return (
    <h3 className="mb-1.5 flex flex-wrap items-baseline gap-x-2 text-sm font-semibold">
      <span className="flex items-center gap-1.5">
        <Icon className="size-4 text-muted-foreground" aria-hidden /> {children}
      </span>
      {note && <span className="text-xs font-normal text-muted-foreground">{note}</span>}
    </h3>
  );
}

const DEFAULT_HEADINGS: Record<string, string> = {
  answer: "Short answer", fact: "What the data shows", risk: "What could happen", risk_col: "Could happen",
  prepare: "How to prepare", ask: "Questions to raise", reference: "Reference list", gap: "What this data does not cover",
};
const BRIEF_LABEL: Record<string, string> = { impact: "Impact assessment", meeting: "Meeting brief" };

/**
 * Ask in Outlook mode: short answer, the measured facts it rests on, a risk table, how to prepare, and what the
 * data does not cover. Facts are written by code from the data; everything else is labelled interpretation.
 * The brief (impact assessment for a product manager, meeting brief for a key account manager) sets the headings
 * and adds "questions to raise" and, for a meeting, the client's units from the reference list.
 */
export function OutlookView({ sentences, headings, brief, eventDay }: {
  sentences: Sentence[];
  headings?: Record<string, string>;
  brief?: string;
  eventDay?: string | null;
}) {
  const h = { ...DEFAULT_HEADINGS, ...headings };
  const by = (s: Sentence["section"]) => sentences.filter((x) => x.section === s);
  const answer = by("answer"), facts = by("fact"), risks = by("risk"), prepare = by("prepare"), gaps = by("gap");
  const asks = by("ask"), refs = by("reference");

  return (
    <div className="space-y-5 text-[0.95rem]">
      {brief && BRIEF_LABEL[brief] && (
        <p className="text-xs font-medium uppercase tracking-wide text-muted-foreground">
          {BRIEF_LABEL[brief]}
          {eventDay && ` · about ${new Date(eventDay).toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long", timeZone: "UTC" })}`}
        </p>
      )}
      {answer.length > 0 && (
        <section className="rounded-lg border bg-muted/40 px-3.5 py-3">
          <Heading icon={Lightbulb} note="interpretation of the facts below">{h.answer}</Heading>
          <div className="space-y-1.5">
            {answer.map((s, i) => <VerifiedSentence key={i} sentence={s} />)}
          </div>
        </section>
      )}

      {risks.length > 0 && (
        <section>
          <Heading icon={TriangleAlert} note="possibilities, not forecasts: each rests on the cited facts">
            {h.risk}
          </Heading>
          <div className="overflow-x-auto rounded-lg border">
            <table className="w-full min-w-[640px] text-sm">
              <thead className="bg-muted/50 text-left text-xs text-muted-foreground">
                <tr>
                  <th className="px-3 py-2 font-medium">{h.risk_col}</th>
                  <th className="px-3 py-2 font-medium">Likelihood</th>
                  <th className="px-3 py-2 font-medium">Why</th>
                  <th className="px-3 py-2 font-medium">Watch for</th>
                  <th className="px-3 py-2 font-medium">Based on</th>
                </tr>
              </thead>
              <tbody>
                {risks.map((s, i) => {
                  const [risk, lik, why, watch] = riskCells(s.text);
                  const mark = markForSentence(s);
                  return (
                    <tr key={i} className="border-t align-top">
                      <td className="px-3 py-2 font-medium">{risk}</td>
                      <td className="px-3 py-2">
                        <span className={cn("rounded border px-1.5 py-0.5 text-xs font-medium capitalize",
                                            LIKELIHOOD[lik] ?? "bg-muted text-muted-foreground")}>
                          {lik || "unclear"}
                        </span>
                      </td>
                      <td className="px-3 py-2">{why}</td>
                      <td className="px-3 py-2">{watch}</td>
                      <td className="px-3 py-2">
                        <div className="flex flex-wrap gap-1">
                          {s.citations.map((c) => <SourceChip key={`${c.type}:${c.id}`} chip={chipFromCitation(c)} />)}
                          {mark && <VerdictMark detail={mark} />}
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {prepare.length > 0 && (
        <section>
          <Heading icon={ListChecks} note="advice">{h.prepare}</Heading>
          <ul className="list-disc space-y-1.5 pl-5">
            {prepare.map((s, i) => <li key={i}><VerifiedSentence sentence={s} /></li>)}
          </ul>
        </section>
      )}

      {asks.length > 0 && (
        <section>
          <Heading icon={MessageCircleQuestion} note="questions to put to people, not facts">{h.ask}</Heading>
          <ul className="list-disc space-y-1.5 pl-5">
            {asks.map((s, i) => <li key={i}><VerifiedSentence sentence={s} /></li>)}
          </ul>
        </section>
      )}

      {facts.length > 0 && (
        <section>
          <Heading icon={ShieldAlert} note="measured, written from the data by code, each with its source">
            {h.fact}
          </Heading>
          <ul className="list-disc space-y-1.5 pl-5">
            {facts.map((s, i) => <li key={i}><VerifiedSentence sentence={s} /></li>)}
          </ul>
        </section>
      )}

      {refs.length > 0 && (
        <section>
          <Heading icon={BookMarked} note="from a reference list with public links, not measured by the pipeline">{h.reference}</Heading>
          <ul className="list-disc space-y-1 pl-5 text-sm">
            {refs.map((s, i) => {
              const m = s.text.match(/^(.*?)\s*\((https?:[^)]+)\)\.?$/);
              return (
                <li key={i}>
                  {m ? m[1] : s.text}{" "}
                  {m && <a href={m[2]} target="_blank" rel="noreferrer" className="text-xs text-muted-foreground underline underline-offset-2">source</a>}
                </li>
              );
            })}
          </ul>
        </section>
      )}

      {gaps.length > 0 && (
        <section>
          <Heading icon={CircleHelp} note="what you may be missing">{h.gap}</Heading>
          <ul className="list-disc space-y-1 pl-5 text-muted-foreground">
            {gaps.map((s, i) => <li key={i}>{s.text}</li>)}
          </ul>
        </section>
      )}
    </div>
  );
}
