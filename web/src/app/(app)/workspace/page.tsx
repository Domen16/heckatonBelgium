import type { Metadata } from "next";
import Link from "next/link";
import { redirect } from "next/navigation";
import { LayoutTemplate, ShieldCheck, SlidersHorizontal } from "lucide-react";
import { api, can, getMe, toResult, unwrap } from "@/lib/api/server";
import type { Profile, Workspace } from "@/lib/api/persona-models";
import { PageHeader } from "@/components/page-header";
import { ErrorPanel } from "@/components/error-panel";
import { ToneBadge } from "@/components/tone-badge";
import { Button } from "@/components/ui/button";
import { WorkspaceGrid } from "@/components/workspace/workspace-grid";

export const metadata: Metadata = { title: "My workspace" };

/** The personalised homepage: the widgets of my persona (or my own layout), filled with data ranked for me. */
export default async function WorkspacePage() {
  const [me, ws] = await Promise.all([getMe(), toResult(() => unwrap<Workspace>(api().GET("/me/workspace")))]);
  if (!ws.ok) return <ErrorPanel title="Could not load your workspace" message={ws.message} />;
  if (ws.data.needs_onboarding || !ws.data.persona || !ws.data.profile) redirect("/onboarding");
  const p = ws.data.persona;
  const workspace = ws.data as Workspace & { profile: Profile };
  return (
    <div data-full>
      <PageHeader
        title={
          <span className="flex flex-wrap items-center gap-2">
            {p.name} workspace
            <ToneBadge tone={p.kind === "operational" ? "info" : "neutral"}>{p.kind === "operational" ? "Operational persona" : "Functional persona"}</ToneBadge>
            {workspace.profile.is_demo && <ToneBadge tone="warning">Demo profile</ToneBadge>}
          </span>
        }
        description={`${me.display_name} · ${p.department}`}
        actions={
          <>
            <Button size="sm" variant="outline" asChild>
              <Link href="/settings/profile">
                <SlidersHorizontal aria-hidden /> Preferences
              </Link>
            </Button>
            <Button size="sm" variant="outline" asChild>
              <Link href="/settings/profile#layout">
                <LayoutTemplate aria-hidden /> Layout{workspace.customised ? " (custom)" : ""}
              </Link>
            </Button>
          </>
        }
      />
      <details className="mb-4 rounded-lg border bg-card px-4 py-2.5 text-sm shadow-xs">
        <summary className="cursor-pointer select-none">
          <span className="text-muted-foreground">{p.summary}</span>
        </summary>
        <div className="mt-2 grid gap-4 md:grid-cols-2">
          <div>
            <p className="text-xs font-semibold tracking-wide text-muted-foreground uppercase">Responsibilities</p>
            <ul className="mt-1 list-disc space-y-0.5 pl-5">
              {p.responsibilities.map((r) => <li key={r}>{r}</li>)}
            </ul>
          </div>
          <div>
            <p className="text-xs font-semibold tracking-wide text-muted-foreground uppercase">Data sources</p>
            <p className="mt-1">{p.data_sources.join(" · ")}</p>
            {p.source_note && <p className="mt-2 text-xs text-muted-foreground">{p.source_note}</p>}
          </div>
        </div>
      </details>
      <WorkspaceGrid workspace={workspace} canAsk={can(me, "ask")} />
      <p className="mt-6 flex items-start gap-2 text-xs text-muted-foreground">
        <ShieldCheck className="mt-0.5 size-3.5 shrink-0" aria-hidden />
        Read-only. Public data from approved sources{workspace.profile.is_demo ? " and a clearly labelled demo profile" : ""}. Your persona changes what is shown
        and how it is ranked, never what you may do: permissions come from your access role ({me.role}). No access to Elia&apos;s EMS, SCADA,
        SharePoint or other operational systems.
      </p>
    </div>
  );
}
