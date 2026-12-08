"use client";

import { useEffect, useState, useTransition } from "react";
import { toast } from "sonner";
import { CircleDollarSign, Loader2, Play, TerminalSquare, X } from "lucide-react";
import type { AgentJob, AgentJobDef, AgentJobs, AgentJobStatus, AgentKey } from "@/lib/api/models";
import { fmtDateTime, timeAgo } from "@/lib/format";
import { Button } from "@/components/ui/button";
import {
  Dialog, DialogClose, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger,
} from "@/components/ui/dialog";
import { Panel } from "@/components/panel";
import { ToneBadge, type Tone } from "@/components/tone-badge";
import { agentJobs, cancelAgentJob, startAgentJob } from "../actions";

const STATUS: Record<AgentJobStatus, { label: string; tone: Tone }> = {
  queued: { label: "Waiting for the runner", tone: "info" },
  running: { label: "Running", tone: "info" },
  ok: { label: "Done", tone: "success" },
  capped: { label: "Stopped at the daily AI budget", tone: "warning" },
  failed: { label: "Failed", tone: "danger" },
  cancelled: { label: "Cancelled", tone: "neutral" },
};

const active = (j: AgentJob) => j.status === "queued" || j.status === "running";

function RunButton({ agent, def, busy, budget, onQueued }: {
  agent: AgentKey;
  def: AgentJobDef;
  busy: boolean;
  budget: { today: number; cap: number };
  onQueued: (j: AgentJob) => void;
}) {
  const [open, setOpen] = useState(false);
  const [pending, start] = useTransition();
  const run = () =>
    start(async () => {
      const r = await startAgentJob(agent, def.key);
      if (r.ok) {
        toast.success(`Queued: ${def.label}`);
        onQueued(r.data);
        setOpen(false);
      } else toast.error(r.message);
    });

  const button = (
    <Button variant={def.paid ? "outline" : "default"} size="sm" disabled={busy || pending} onClick={def.paid ? undefined : run}>
      {pending ? <Loader2 className="animate-spin" aria-hidden /> : <Play aria-hidden />}
      {busy ? "Queued or running" : "Run"}
    </Button>
  );
  if (!def.paid) return button;
  // A paid job asks first and says what is left of today's budget; the agent itself stops at the cap.
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>{button}</DialogTrigger>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>{def.label}?</DialogTitle>
          <DialogDescription>
            This job calls a language model. Today ${budget.today.toFixed(2)} of the ${budget.cap.toFixed(2)} daily AI budget is spent; the
            job stops by itself at the cap and picks up where it left off next time. Work already done is never paid for twice.
          </DialogDescription>
        </DialogHeader>
        <p className="rounded-md bg-muted px-2 py-1 font-mono text-xs">{def.command}</p>
        <DialogFooter>
          <DialogClose asChild>
            <Button variant="outline">Cancel</Button>
          </DialogClose>
          <Button onClick={run} disabled={pending}>
            {pending ? <Loader2 className="animate-spin" aria-hidden /> : <Play aria-hidden />} Run
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

/** Start one of this agent's whitelisted jobs and follow it until it ends. */
export function RunPanel({ agent, defs, initial, budget, now }: {
  agent: AgentKey;
  defs: AgentJobDef[];
  initial: AgentJobs;
  budget: { today: number; cap: number };
  now: number;
}) {
  const [jobs, setJobs] = useState(initial);
  const [clock, setClock] = useState(now);
  const anyActive = jobs.items.some(active);

  // Poll only while something is queued or running.
  useEffect(() => {
    if (!anyActive) return;
    const t = setInterval(async () => {
      const r = await agentJobs(agent);
      if (r.ok) setJobs(r.data);
      setClock(Date.now());
    }, 4000);
    return () => clearInterval(t);
  }, [agent, anyActive]);

  const waiting = jobs.items.find((j) => j.status === "queued" && clock - Date.parse(j.requested_at) > 20_000);
  const [cancelling, startCancel] = useTransition();

  return (
    <Panel
      title="Run this agent"
      icon={TerminalSquare}
      hint="Only these fixed jobs can be started, the same steps as the daily pipeline. The runner on the server starts them one at a time."
    >
      {defs.length === 0 ? (
        <p className="text-sm text-muted-foreground">
          This agent is not started by hand: it runs when people use it (questions, briefings) or as part of another agent&apos;s job.
        </p>
      ) : (
        <ul className="divide-y">
          {defs.map((d) => (
            <li key={d.key} className="flex items-center gap-3 py-2">
              <div className="min-w-0 flex-1">
                <p className="text-sm font-medium">{d.label}</p>
                <p className="flex flex-wrap items-center gap-1.5 text-xs text-muted-foreground">
                  {d.paid ? (
                    <span className="inline-flex items-center gap-1 text-warning">
                      <CircleDollarSign className="size-3.5" aria-hidden /> Uses AI
                    </span>
                  ) : (
                    <span className="text-success">No AI, $0</span>
                  )}
                  <span className="font-mono">{d.command}</span>
                </p>
              </div>
              <RunButton
                agent={agent}
                def={d}
                budget={budget}
                busy={jobs.items.some((j) => j.job === d.key && active(j))}
                onQueued={(j) => setJobs((s) => ({ ...s, items: [j, ...s.items] }))}
              />
            </li>
          ))}
        </ul>
      )}

      {waiting && (
        <p className="mt-3 rounded-md border border-warning/30 bg-warning-soft p-2 text-xs text-warning">
          No runner has picked this job up yet. On the server, start it with{" "}
          <code className="font-mono">powershell -File scripts\agent_runner.ps1</code>
          {jobs.runner_last_seen ? ` (it last ran a job ${timeAgo(jobs.runner_last_seen, clock)}).` : "."}
        </p>
      )}

      {jobs.items.length > 0 && (
        <>
          <h3 className="mt-4 mb-1 text-xs font-semibold text-muted-foreground">Recent jobs</h3>
          <ul className="divide-y">
            {jobs.items.map((j) => {
              const s = STATUS[j.status];
              return (
                <li key={j.id} className="py-2 text-sm">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-medium">{j.label}</span>
                    <ToneBadge tone={s.tone}>
                      {active(j) && <Loader2 className="mr-1 inline size-3 animate-spin" aria-hidden />}
                      {s.label}
                    </ToneBadge>
                    <span className="text-xs text-muted-foreground" title={fmtDateTime(j.requested_at)}>
                      #{j.id} · {j.requested_by} · {timeAgo(j.requested_at, clock)}
                      {j.started_at && j.finished_at &&
                        ` · ${Math.max(1, Math.round((Date.parse(j.finished_at) - Date.parse(j.started_at)) / 1000))} s`}
                    </span>
                    {j.status === "queued" && (
                      <Button
                        variant="ghost"
                        size="sm"
                        className="ml-auto h-7"
                        disabled={cancelling}
                        onClick={() =>
                          startCancel(async () => {
                            const r = await cancelAgentJob(agent, j.id);
                            if (r.ok) setJobs((x) => ({ ...x, items: x.items.map((y) => (y.id === j.id ? { ...y, status: "cancelled" } : y)) }));
                            else toast.error(r.message);
                          })
                        }
                      >
                        <X aria-hidden /> Cancel
                      </Button>
                    )}
                  </div>
                  {j.output && (
                    <details className="mt-1">
                      <summary className="cursor-pointer text-xs text-primary">What it printed</summary>
                      <pre className="mt-1 max-h-64 overflow-auto rounded-md bg-muted p-2 text-[0.7rem] leading-snug whitespace-pre-wrap">{j.output}</pre>
                    </details>
                  )}
                </li>
              );
            })}
          </ul>
        </>
      )}
    </Panel>
  );
}
