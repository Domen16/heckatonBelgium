"use client";

import { useRef, useState } from "react";
import { ArrowUp, Loader2, Sparkles } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { MAX_QUESTION_LENGTH } from "./limits";

const EXAMPLES = [
  "What was the highest imbalance price on 3 December, and when?",
  "Who was fined under REMIT, by whom, and how much?",
  "What has CREG published recently about balancing?",
  "What was the lowest imbalance price on 3 December?",
];

/** The question box (Enter sends) and, before the first question, a few examples to try. */
export function QuestionForm({
  pending,
  showExamples,
  onAsk,
  initial = "",
  placeholder = "Ask about prices, imbalance, or what CREG, ACER and Elia published…",
}: {
  pending: boolean;
  showExamples: boolean;
  onAsk: (question: string) => void;
  /** pre-filled text, e.g. from an area screen; the user still presses Ask */
  initial?: string;
  placeholder?: string;
}) {
  const [question, setQuestion] = useState(initial);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const submit = () => {
    if (pending || question.trim().length < 2) return;
    onAsk(question.trim());
    setQuestion("");
  };

  return (
    <>
      {showExamples && (
        <div className="mb-3">
          <p className="mb-2 flex items-center gap-1.5 text-xs font-medium text-muted-foreground">
            <Sparkles className="size-3.5" aria-hidden /> Try one of these
          </p>
          <div className="flex flex-wrap gap-2">
            {EXAMPLES.map((q) => (
              <button
                key={q}
                type="button"
                onClick={() => {
                  setQuestion(q);
                  inputRef.current?.focus();
                }}
                className="rounded-full border bg-surface px-3 py-1.5 text-left text-sm transition-colors hover:border-primary/40 hover:bg-accent hover:text-accent-foreground"
              >
                {q}
              </button>
            ))}
          </div>
        </div>
      )}
      <form
        onSubmit={(e) => {
          e.preventDefault();
          submit();
        }}
        className="rounded-lg border bg-card p-2 shadow-xs focus-within:ring-2 focus-within:ring-ring/40"
      >
        <label htmlFor="question" className="sr-only">
          Your question
        </label>
        <Textarea
          id="question"
          ref={inputRef}
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              submit();
            }
          }}
          maxLength={MAX_QUESTION_LENGTH}
          rows={2}
          placeholder={placeholder}
          className="min-h-16 resize-none border-0 bg-transparent shadow-none focus-visible:ring-0"
        />
        <div className="flex items-center justify-between gap-2 px-1 pt-1">
          <span className="text-xs text-muted-foreground">Enter to send · Shift+Enter for a new line · about $0.001 per answer</span>
          <Button type="submit" size="icon" disabled={pending || question.trim().length < 2} aria-label="Ask">
            {pending ? <Loader2 className="animate-spin" aria-hidden /> : <ArrowUp aria-hidden />}
          </Button>
        </div>
      </form>

    </>
  );
}
