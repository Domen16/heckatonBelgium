import type { Metadata } from "next";
import { Lock } from "lucide-react";
import { can, getMe } from "@/lib/api/server";
import { BackLink } from "@/components/back-link";
import { PageHeader } from "@/components/page-header";
import { OnboardForm } from "./onboard-form";
import { EmptyState } from "@/components/empty-state";

export const metadata: Metadata = { title: "Add a source" };

export default async function OnboardPage() {
  const me = await getMe();
  return (
    <>
      <BackLink href="/sources">Sources</BackLink>
      <PageHeader
        title="Add a source"
        description="The onboarding agent checks robots.txt, finds the terms, detects the feed type, drafts a config and previews two items. It only ever creates a PROPOSED source: an approver still has to approve it."
      />
      {can(me, "onboard") ? (
        <OnboardForm />
      ) : (
        <EmptyState icon={Lock} title="Adding sources is not part of your role">
          Viewers can read the registry. Proposers, approvers and admins can add sources.
        </EmptyState>
      )}
    </>
  );
}
