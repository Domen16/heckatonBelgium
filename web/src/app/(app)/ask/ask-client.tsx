"use client";

import { useRef, useState, useTransition } from "react";
import { Skeleton } from "@/components/ui/skeleton";
import { ErrorPanel } from "@/components/error-panel";
import { ProgressSteps } from "@/components/progress-steps";
import type { AskResult } from "@/lib/api/models";
import { askAction } from "./actions";
import { AnswerView } from "./answer-view";
import { QuestionForm } from "./question-form";

type Turn =
  | { id: number; question: string; state: "pending" }
  | { id: number; question: string; state: "done"; result: AskResult }
  | { id: number; question: string; state: "error"; message: string };

const STEPS = ["Looking up approved data and documents", "Checking every citation and number", "Verifying meaning with a second model"];

/** Keeps this session's questions and answers (newest first) and sends each question to the agent. */
export function AskClient({ initialQuestion = "" }: { initialQuestion?: string }) {
  const [turns, setTurns] = useState<Turn[]>([]);
  const [pending, start] = useTransition();
  const nextId = useRef(1);

  function ask(question: string) {
    const id = nextId.current++;
    setTurns((t) => [{ id, question, state: "pending" }, ...t]);
    start(async () => {
      let next: Turn;
      try {
        const r = await askAction(question);
        next = r.ok ? { id, question, state: "done", result: r.data } : { id, question, state: "error", message: r.message };
      } catch {
        next = { id, question, state: "error", message: "The request failed. Check your connection and try again." };
      }
      setTurns((t) => t.map((x) => (x.id === id ? next : x)));
    });
  }

  return (
    <div className="space-y-5">
      <QuestionForm pending={pending} showExamples={turns.length === 0} onAsk={ask} initial={initialQuestion} />
      <ol className="space-y-4" aria-live="polite">
        {turns.map((t) => (
          <li key={t.id}>
            <article className="overflow-hidden rounded-lg border bg-card shadow-xs">
              <header className="border-b bg-muted/40 px-4 py-2.5">
                <p className="text-sm font-medium">{t.question}</p>
              </header>
              <div className="px-4 py-3">
                {t.state === "pending" && (
                  <div className="space-y-3">
                    <ProgressSteps steps={STEPS} />
                    <Skeleton className="h-4 w-full" />
                    <Skeleton className="h-4 w-2/3" />
                  </div>
                )}
                {t.state === "error" && <ErrorPanel title="No answer" message={t.message} />}
                {t.state === "done" && <AnswerView r={t.result} />}
              </div>
            </article>
          </li>
        ))}
      </ol>
    </div>
  );
}
