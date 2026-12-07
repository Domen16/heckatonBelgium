import type { Metadata } from "next";
import { Link2, Palette, ShieldCheck, UserRound } from "lucide-react";
import { api, getMe, toResult, unwrap } from "@/lib/api/server";
import { PageHeader } from "@/components/page-header";
import { Panel } from "@/components/panel";
import { DefinitionList } from "@/components/definition-list";
import { ErrorPanel } from "@/components/error-panel";
import { ThemePicker } from "./theme-picker";

export const metadata: Metadata = { title: "Settings" };

interface Channels {
  linked: { channel: string; external_id: string; linked_by: string | null; linked_at: string; note: string | null }[];
  teams_webhook: string | null;
  whatsapp: string;
  email: string;
}

/** Your account, how Market Radar reaches you, and how it looks. Roles and channel links are set by an admin. */
export default async function SettingsPage() {
  const [me, ch] = await Promise.all([getMe(), toResult(() => unwrap<Channels>(api().GET("/me/channels")))]);
  return (
    <>
      <PageHeader title="Settings" description="Your account, your channels and how the app looks." />
      <div className="space-y-4">
        <Panel title="Account" icon={UserRound}>
          <DefinitionList
            items={[
              ["Name", me.display_name],
              ["Username", me.username],
              ["Job", me.job_title],
              ["Products", me.products.join(", ")],
              ["Regions", me.regions.join(", ")],
              ["Sign-in", me.is_demo ? "Demo account (Microsoft Entra ID comes later)" : "Microsoft Entra ID"],
            ]}
          />
        </Panel>
        <Panel title="Role and permissions" icon={ShieldCheck} hint="Set by an administrator.">
          <p className="text-sm">
            <span className="font-semibold capitalize">{me.role}</span>
            <span className="text-muted-foreground"> · {me.permissions.join(", ")}</span>
          </p>
        </Panel>
        <Panel title="Channels" icon={Link2} hint="Where alerts, digests and answers can reach you. An administrator links chat accounts.">
          {!ch.ok ? (
            <ErrorPanel title="Could not load your channels" message={ch.message} />
          ) : (
            <DefinitionList
              items={[
                ["Microsoft Teams", ch.data.teams_webhook ? `set up (${ch.data.teams_webhook})` : "not set up"],
                ["WhatsApp", ch.data.whatsapp],
                ["E-mail", ch.data.email],
                ["Linked accounts", ch.data.linked.length ? ch.data.linked.map((l) => `${l.channel}: ${l.external_id}`).join(", ") : "none"],
              ]}
            />
          )}
        </Panel>
        <Panel title="Appearance" icon={Palette}>
          <ThemePicker />
        </Panel>
      </div>
    </>
  );
}
