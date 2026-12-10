"use client";

import { useState, useTransition } from "react";
import { Loader2, Sparkles } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import type { AskResult } from "@/lib/api/models";
import { AnswerView } from "../ask/answer-view";
import { MAX_QUESTION_LENGTH } from "../ask/limits";
import { drawAction } from "./actions";

const yesterday = () => {
  const d = new Date(Date.now() - 86_400_000);
  return d.toLocaleDateString("en-GB", { day: "numeric", month: "long", timeZone: "UTC" });
};

/** Ask for a chart in words; the Ask agent picks what to draw and code fetches approved values only. */
export function DrawBox() {
  const [text, setText] = useState("");
  const [result, setResult] = useState<AskResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [pending, start] = useTransition();
  const examples = [
    `Plot the imbalance price and its estimate on ${yesterday()}`,
    `Show the aFRR and mFRR offered upward on ${yesterday()}`,
    "Chart the day-ahead price in Belgium as daily bars for the last 7 days",
    "Show the distribution of the system imbalance last week",
  ];

  const run = (q: string) => {
    setText(q);
    setError(null);
    start(async () => {
      const r = await drawAction(q);
      if (r.ok) setResult(r.data);
      else {
        setResult(null);
        setError(r.message);
      }
    });
  };

  return (
    <div className="space-y-3">
      <form
        className="space-y-2"
        onSubmit={(e) => {
          e.preventDefault();
          run(text);
        }}
      >
        <Textarea
          value={text}
          onChange={(e) => setText(e.target.value)}
          maxLength={MAX_QUESTION_LENGTH}
          rows={2}
          placeholder="e.g. Plot the system imbalance and the ACE on 9 December"
          aria-label="Describe the chart"
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              if (text.trim()) run(text);
            }
          }}
        />
        <div className="flex flex-wrap items-center gap-2">
          <Button type="submit" size="sm" disabled={pending || text.trim().length < 2}>
            {pending ? <Loader2 className="size-3.5 animate-spin" /> : <Sparkles className="size-3.5" />} Draw it
          </Button>
          {examples.map((x) => (
            <button
              key={x}
              type="button"
              disabled={pending}
              onClick={() => run(x)}
              className="rounded-full border px-2.5 py-1 text-xs text-muted-foreground hover:bg-accent hover:text-foreground disabled:opacity-50"
            >
              {x}
            </button>
          ))}
        </div>
      </form>
      {pending && <p className="text-sm text-muted-foreground">The agent is choosing the chart and fetching the values…</p>}
      {error && <p className="text-sm text-danger">{error}</p>}
      {result && !pending && (
        <div className="space-y-2">
          {!(result.blocks ?? []).some((b) => b.type === "chart") && (
            <p className="text-sm text-muted-foreground">The agent answered without a chart. Try naming a series and a day.</p>
          )}
          <AnswerView r={result} />
        </div>
      )}
    </div>
  );
}
