import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { Check, Contrast, CornerDownRight, Cpu, MessageCircle, ShieldCheck, TriangleAlert, X } from "lucide-react";
import { api, toResult, unwrap } from "@/lib/api/server";
import type { AgentRun, RunVerdict, VerifierVerdict } from "@/lib/api/models";
import { AGENT_INFO, fmtMetric, fmtTokens } from "@/lib/domain/agents";
import { fmtDateTime } from "@/lib/format";
import { BackLink } from "@/components/back-link";
import { ErrorPanel } from "@/components/error-panel";
import { Panel } from "@/components/panel";
import { DefinitionList } from "@/components/definition-list";
import { ToneBadge, type Tone } from "@/components/tone-badge";
import { AgentIcon } from "@/components/agents/agent-icon";

export const metadata: Metadata = { title: "Agent run" };

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

const VERDICT: Record<VerifierVerdict, { label: string; tone: Tone; icon: typeof Check }> = {
  supported: { label: "Supported", tone: "success", icon: Check },
  partly: { label: "Partly supported", tone: "warning", icon: Contrast },
  not_supported: { label: "Not supported", tone: "danger", icon: X },
  not_verified: { label: "Not verified", tone: "warning", icon: TriangleAlert },
};

function secs(from: string, to: string) {
  const s = (Date.parse(to) - Date.parse(from)) / 1000;
  return s < 1 ? "under 1 s" : s < 120 ? `${s.toFixed(1)} s` : `${Math.round(s / 60)} min`;
}

function Verdicts({ items }: { items: RunVerdict[] }) {
  return (
    <ol className="divide-y">
      {items.map((v) => {
        const s = VERDICT[v.verdict];
        const Icon = s.icon;
        return (
          <li key={`${v.at}-${v.n}`} className="flex gap-3 py-2.5">
            <span className="w-5 shrink-0 pt-0.5 text-right text-xs text-muted-foreground tabular-nums">{v.n}</span>
            <div className="min-w-0 flex-1">
              <p className="text-sm leading-snug">{v.sentence}</p>
              {v.reason && <p className="mt-1 text-xs text-muted-foreground">{v.reason}</p>}
              <p className="mt-1 flex flex-wrap gap-x-3 text-[0.7rem] text-muted-foreground">
                {v.cited.length > 0 && <span>cites {v.cited.join(", ")}</span>}
                <span>{v.model}</span>
                {v.latency_ms != null && <span>{(v.latency_ms / 1000).toFixed(1)} s</span>}
              </p>
            </div>
            <ToneBadge tone={s.tone} className="shrink-0 gap-1">
              <Icon className="size-3" aria-hidden /> {s.label}
            </ToneBadge>
          </li>
        );
      })}
    </ol>
  );
}

/** One run of one agent, step by step: each model call, what it cost, and what the verifier said. */
export default async function AgentRunPage({ params }: PageProps<"/agents/runs/[id]">) {
  const id = (await params).id;
  if (!UUID.test(id)) notFound();
  const r = await toResult(() => unwrap<AgentRun>(api().GET("/agents/runs/{run_id}", { params: { path: { run_id: id } } })));
  if (!r.ok && r.status === 404) notFound();
  if (!r.ok) return <ErrorPanel title="Could not load this run" message={r.message} />;
  const run = r.data;
  const info = AGENT_INFO[run.agent];
  const maxTokens = Math.max(1, ...run.steps.map((s) => s.tokens_in + s.tokens_out));
  const oneLabel = new Set(run.steps.map((s) => s.question)).size === 1;

  return (
    <div data-wide>
      <BackLink href="/agents">Agents</BackLink>
      <div className="mb-5 flex items-start gap-3">
        <AgentIcon agent={run.agent} className="size-10 [&_svg]:size-5" />
        <div className="min-w-0">
          <p className="text-sm font-medium text-muted-foreground">{info.name}</p>
          <h1 className="font-heading text-xl font-semibold tracking-tight break-words">{run.title}</h1>
          <p className="mt-0.5 text-xs break-all text-muted-foreground">
            {run.label && run.label !== run.title && <>Logged as “{run.label}” · </>}
            <span className="font-mono">{run.run_id}</span>
          </p>
        </div>
      </div>

      {run.parent && (
        <Link
          href={`/agents/runs/${run.parent.run_id}`}
          className="mb-4 flex items-center gap-2 rounded-lg border bg-info-soft px-4 py-2.5 text-sm text-info hover:underline"
        >
          <CornerDownRight className="size-4 shrink-0" aria-hidden />
          This call checked the Q&A agent&apos;s answer to: “{run.parent.question}”
        </Link>
      )}

      <div className="grid gap-4 lg:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
        <div className="space-y-4">
          <Panel title={`Model calls (${run.steps.length})`} icon={Cpu} hint="In order. The bar shows each call's tokens (prompt + reply) against the largest call.">
            <ol className="space-y-2.5">
              {run.steps.map((s, i) => {
                const total = s.tokens_in + s.tokens_out;
                return (
                  <li key={s.id} className="flex items-start gap-3">
                    <span className="mt-0.5 flex size-6 shrink-0 items-center justify-center rounded-full border bg-surface text-xs font-semibold tabular-nums">
                      {i + 1}
                    </span>
                    <div className="min-w-0 flex-1">
                      <p className="flex flex-wrap items-baseline gap-x-2 text-sm">
                        <span className="font-medium">{s.model}</span>
                        <span className="text-xs text-muted-foreground">{i === 0 ? "start" : `+${secs(run.started_at, s.at)}`}</span>
                      </p>
                      {!oneLabel && s.question && <p className="text-xs text-muted-foreground">{s.question}</p>}
                      <div className="mt-1 h-1.5 overflow-hidden rounded-full bg-muted" aria-hidden>
                        <div className="h-full rounded-full bg-primary" style={{ width: `${Math.max(2, (total / maxTokens) * 100)}%` }} />
                      </div>
                      <p className="mt-0.5 text-[0.7rem] text-muted-foreground tabular-nums">
                        {s.tokens_in.toLocaleString("en-GB")} in · {s.tokens_out.toLocaleString("en-GB")} out · {fmtMetric(s.cost_usd, "usd")}
                      </p>
                    </div>
                  </li>
                );
              })}
            </ol>
          </Panel>

          {run.verdicts.length > 0 && (
            <Panel title="Verdicts of this call" icon={ShieldCheck} hint="The verifier's judgement of each sentence it was given. Not supported sentences are removed before anyone sees them.">
              <Verdicts items={run.verdicts} />
            </Panel>
          )}

          {run.checks.map((c) => (
            <Panel
              key={c.run_id}
              title="Checked by the verifier"
              icon={ShieldCheck}
              hint={`${c.model}, ${fmtDateTime(c.at)}`}
              actions={
                <Link href={`/agents/runs/${c.run_id}`} className="text-xs font-medium text-primary hover:underline">
                  Open verifier call
                </Link>
              }
            >
              <Verdicts items={c.verdicts} />
            </Panel>
          ))}
        </div>

        <div className="space-y-4">
          <Panel title="Summary">
            <DefinitionList
              items={[
                ["Started", fmtDateTime(run.started_at)],
                ["Took", run.steps.length > 1 ? secs(run.started_at, run.ended_at) : null],
                ["Model calls", String(run.steps.length)],
                ["Models", run.models.join(", ")],
                ["Tokens in", run.tokens_in.toLocaleString("en-GB")],
                ["Tokens out", `${run.tokens_out.toLocaleString("en-GB")} (incl. reasoning)`],
                ["Total", fmtTokens(run.tokens_in + run.tokens_out)],
                ["Cost", fmtMetric(run.cost_usd, "usd")],
              ]}
            />
          </Panel>
          {run.chat.length > 0 && (
            <Panel title="Asked over chat" icon={MessageCircle}>
              <ul className="space-y-1 text-sm">
                {run.chat.map((c) => (
                  <li key={c.id}>
                    {c.channel} · {c.username ?? "unknown sender"} · {c.status}
                    <span className="block text-xs text-muted-foreground">{fmtDateTime(c.at)}</span>
                  </li>
                ))}
              </ul>
            </Panel>
          )}
        </div>
      </div>
    </div>
  );
}
