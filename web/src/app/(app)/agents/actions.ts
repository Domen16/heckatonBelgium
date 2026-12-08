"use server";

import { revalidatePath } from "next/cache";
import { api, toResult, unwrap } from "@/lib/api/server";
import type { ActionResult } from "@/lib/api/result";
import type { AgentJob, AgentJobs, AgentKey } from "@/lib/api/models";

/** Queues one whitelisted job; the host runner (scripts/agent_runner.ps1) starts it. */
export async function startAgentJob(agent: AgentKey, job: string): Promise<ActionResult<AgentJob>> {
  const r = await toResult(() =>
    unwrap<AgentJob>(api().POST("/agents/{agent}/jobs", { params: { path: { agent } }, body: { job } })),
  );
  revalidatePath(`/agents/${agent}`);
  return r;
}

export async function cancelAgentJob(agent: AgentKey, id: number): Promise<ActionResult<unknown>> {
  const r = await toResult(() => unwrap(api().POST("/agents/jobs/{jid}/cancel", { params: { path: { jid: id } } })));
  revalidatePath(`/agents/${agent}`);
  return r;
}

/** The agent's latest jobs, for the Run panel to poll while one is queued or running. */
export async function agentJobs(agent: AgentKey): Promise<ActionResult<AgentJobs>> {
  return toResult(() => unwrap<AgentJobs>(api().GET("/agents/jobs", { params: { query: { agent, limit: 8 } } })));
}
