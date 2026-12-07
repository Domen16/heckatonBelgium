import { CircleCheck, CircleX } from "lucide-react";
import type { OnboardResult } from "@/lib/api/models";
import { Panel } from "@/components/panel";

/** What the onboarding agent did, step by step, and whether it passed. */
export function OnboardLog({ result }: { result: OnboardResult }) {
  const title = result.ok ? (result.dry_run ? "Check passed: nothing written yet" : "Proposed source written") : "The agent stopped";
  return (
    <div aria-live="polite">
      <Panel
        title={
          <>
            {result.ok ? <CircleCheck className="size-4 text-success" aria-hidden /> : <CircleX className="size-4 text-danger" aria-hidden />}
            {title}
          </>
        }
      >
        <pre className="max-h-96 overflow-auto rounded bg-muted p-3 text-xs leading-relaxed whitespace-pre-wrap">{result.log.join("\n")}</pre>
      </Panel>
    </div>
  );
}
