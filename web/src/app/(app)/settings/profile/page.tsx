import type { Metadata } from "next";
import { redirect } from "next/navigation";
import { History, LayoutTemplate } from "lucide-react";
import { api, toResult, unwrap } from "@/lib/api/server";
import type { MyProfile, ProfileOptions, Workspace } from "@/lib/api/persona-models";
import { PageHeader } from "@/components/page-header";
import { Panel } from "@/components/panel";
import { ErrorPanel } from "@/components/error-panel";
import { BackLink } from "@/components/back-link";
import { ProfileForm } from "@/components/workspace/profile-form";
import { LayoutEditor } from "@/components/workspace/layout-editor";
import { formFromProfile } from "@/lib/domain/personas";
import { fmtDateTime } from "@/lib/format";

export const metadata: Metadata = { title: "Preferences" };

interface HistoryRow { id: number; at: string; by_user: string; action: string; persona_before: string | null; persona_after: string | null }

/** Change my persona and interests, rearrange my workspace, and see what changed when. */
export default async function ProfileSettingsPage() {
  const [mine, opts, ws, hist] = await Promise.all([
    toResult(() => unwrap<MyProfile>(api().GET("/me/profile"))),
    toResult(() => unwrap<ProfileOptions>(api().GET("/profile/options"))),
    toResult(() => unwrap<Workspace>(api().GET("/me/workspace"))),
    toResult(() => unwrap<HistoryRow[]>(api().GET("/me/profile/history"))),
  ]);
  if (!mine.ok) return <ErrorPanel title="Could not load your preferences" message={mine.message} />;
  if (mine.data.needs_onboarding || !mine.data.profile) redirect("/onboarding");
  if (!opts.ok) return <ErrorPanel title="Could not load the choices" message={opts.message} />;
  return (
    <div className="mx-auto max-w-4xl">
      <BackLink href="/workspace">My workspace</BackLink>
      <PageHeader title="Preferences" description="Your persona, markets and interests. Personalisation only: your permissions come from your access role." />
      <ProfileForm options={opts.data} initial={formFromProfile(mine.data.profile)} mode="settings" />
      <div id="layout" className="mt-6 scroll-mt-20">
        <Panel title="Workspace layout" icon={LayoutTemplate} hint="Reorder or hide widgets. Reset returns to your persona's layout.">
          {ws.ok ? <LayoutEditor widgets={ws.data.widgets} customised={!!ws.data.customised} /> : <ErrorPanel message={ws.message} />}
        </Panel>
      </div>
      {hist.ok && hist.data.length > 0 && (
        <Panel title="History" icon={History} hint="Every change to your profile, kept for audit (append-only)." className="mt-4">
          <ul className="divide-y text-sm">
            {hist.data.map((h) => (
              <li key={h.id} className="flex gap-3 py-1.5">
                <span className="w-44 shrink-0 text-xs text-muted-foreground tabular-nums">{fmtDateTime(h.at)}</span>
                <span className="w-24 shrink-0">{h.action.replace("_", " ")}</span>
                <span className="min-w-0 flex-1 text-muted-foreground">
                  {h.persona_before && h.persona_before !== h.persona_after ? `${h.persona_before} → ${h.persona_after}` : h.persona_after}
                </span>
                <span className="shrink-0 text-xs text-muted-foreground">by {h.by_user}</span>
              </li>
            ))}
          </ul>
        </Panel>
      )}
    </div>
  );
}
