"use client";

import { useEffect, useRef, useState, useTransition } from "react";
import { useRouter } from "next/navigation";
import { CornerDownRight, PanelLeft } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { Sheet, SheetContent, SheetHeader, SheetTitle, SheetTrigger } from "@/components/ui/sheet";
import { ErrorPanel } from "@/components/error-panel";
import { ProgressSteps } from "@/components/progress-steps";
import type { AskConversationSummary, AskResult, AskTurn } from "@/lib/api/models";
import { askAction } from "./actions";
import { AnswerView } from "./answer-view";
import { ConversationList } from "./conversation-list";
import { QuestionForm } from "./question-form";

type Turn =
  | { id: string; question: string; state: "pending" }
  | { id: string; question: string; state: "done"; result: AskResult }
  | { id: string; question: string; state: "error"; message: string };

const STEPS = ["Looking up approved data and documents", "Checking every citation and number", "Verifying meaning with a second model"];
const FOLLOW_UP_STEPS = ["Reading the conversation so far", ...STEPS];

/**
 * A chat like ChatGPT: saved conversations on the left, the current one oldest-first, the box at the bottom.
 * Every turn is saved by the API; follow-ups are understood from the earlier turns.
 */
export function AskClient({
  conversations,
  conversationId,
  title,
  initialTurns = [],
  initialQuestion = "",
  madeBy,
}: {
  conversations: AskConversationSummary[];
  conversationId: number | null;
  title?: string;
  initialTurns?: AskTurn[];
  initialQuestion?: string;
  /** the "Made by" agent chips, shown on an empty chat */
  madeBy?: React.ReactNode;
}) {
  const router = useRouter();
  const [turns, setTurns] = useState<Turn[]>(() =>
    initialTurns.map((t) => ({ id: `s${t.id}`, question: t.question, state: "done", result: t.result })),
  );
  const [cid, setCid] = useState<number | null>(conversationId);
  const [pending, start] = useTransition();
  const [sheet, setSheet] = useState(false);
  const nextId = useRef(1);
  const endRef = useRef<HTMLDivElement>(null);

  // Keep the newest message in view, like a chat.
  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: turns.length > 1 ? "smooth" : "auto", block: "end" });
  }, [turns]);

  function ask(question: string) {
    const id = `n${nextId.current++}`;
    const followUp = cid !== null;
    setTurns((t) => [...t, { id, question, state: "pending" }]);
    start(async () => {
      let next: Turn;
      try {
        const r = await askAction(question, cid);
        next = r.ok ? { id, question, state: "done", result: r.data } : { id, question, state: "error", message: r.message };
        if (r.ok && r.data.conversation_id && !followUp) {
          // A new chat was saved: give it its own address (the sidebar picks it up on the new page).
          setCid(r.data.conversation_id);
          window.history.replaceState(null, "", `/ask/${r.data.conversation_id}`);
        }
      } catch {
        next = { id, question, state: "error", message: "The request failed. Check your connection and try again." };
      }
      setTurns((t) => t.map((x) => (x.id === id ? next : x)));
      router.refresh(); // sidebar order and titles
    });
  }

  const sidebar = (onNavigate?: () => void) => (
    <ConversationList conversations={conversations} activeId={cid} onNavigate={onNavigate} />
  );

  return (
    <div data-wide className="flex h-[calc(100dvh-4rem-1.25rem-6rem)] gap-6 md:h-[calc(100dvh-4rem-1.25rem-2.5rem)]">
      <aside className="hidden w-64 shrink-0 border-r pr-4 lg:block">{sidebar()}</aside>

      <section className="flex min-w-0 flex-1 flex-col">
        <div className="mb-3 flex items-center gap-2">
          <Sheet open={sheet} onOpenChange={setSheet}>
            <SheetTrigger asChild>
              <Button variant="ghost" size="icon-sm" className="lg:hidden" aria-label="Show conversations">
                <PanelLeft aria-hidden />
              </Button>
            </SheetTrigger>
            <SheetContent side="left" className="p-4">
              <SheetHeader className="p-0">
                <SheetTitle>Conversations</SheetTitle>
              </SheetHeader>
              {sidebar(() => setSheet(false))}
            </SheetContent>
          </Sheet>
          <h1 className="truncate font-heading text-lg font-semibold tracking-tight">
            {title ?? (turns[0]?.question || "New chat")}
          </h1>
        </div>

        <div className="min-h-0 flex-1 overflow-y-auto pr-1" aria-live="polite">
          {turns.length === 0 ? (
            <div className="mx-auto flex h-full max-w-2xl flex-col justify-center pb-8">
              <h2 className="font-heading text-2xl font-semibold tracking-tight">What do you want to know?</h2>
              <p className="mt-1 mb-5 text-sm text-muted-foreground">
                Answers come only from approved sources. Every sentence is checked by code (citations and numbers) and by a
                second model (meaning). Ask follow-ups: the conversation is saved.
              </p>
              {madeBy}
            </div>
          ) : (
            <ol className="mx-auto max-w-3xl space-y-6 pb-4">
              {turns.map((t) => (
                <li key={t.id} className="space-y-3">
                  <div className="flex justify-end">
                    <p className="max-w-[85%] rounded-2xl rounded-br-md bg-primary px-4 py-2 text-sm whitespace-pre-wrap text-primary-foreground">
                      {t.question}
                    </p>
                  </div>
                  <div className="rounded-lg border bg-card px-4 py-3 shadow-xs">
                    {t.state === "pending" && (
                      <div className="space-y-3">
                        <ProgressSteps steps={cid !== null && turns.length > 1 ? FOLLOW_UP_STEPS : STEPS} />
                        <Skeleton className="h-4 w-full" />
                        <Skeleton className="h-4 w-2/3" />
                      </div>
                    )}
                    {t.state === "error" && <ErrorPanel title="No answer" message={t.message} />}
                    {t.state === "done" && (
                      <>
                        {t.result.asked_as && t.result.asked_as.trim() !== t.question.trim() && (
                          <p className="mb-2 flex items-start gap-1.5 text-xs text-muted-foreground">
                            <CornerDownRight className="mt-0.5 size-3.5 shrink-0" aria-hidden />
                            <span>
                              Understood as: <span className="italic">{t.result.asked_as}</span>
                            </span>
                          </p>
                        )}
                        <AnswerView r={t.result} />
                      </>
                    )}
                  </div>
                </li>
              ))}
            </ol>
          )}
          <div ref={endRef} />
        </div>

        <div className="mx-auto w-full max-w-3xl pt-2">
          <QuestionForm
            pending={pending}
            showExamples={turns.length === 0}
            onAsk={ask}
            initial={initialQuestion}
            placeholder={turns.length ? "Ask a follow-up…" : undefined}
          />
        </div>
      </section>
    </div>
  );
}
