import type { Metadata } from "next";
import { Lock } from "lucide-react";
import { getMe, can } from "@/lib/api/server";
import { PageHeader } from "@/components/page-header";
import { MadeBy } from "@/components/agents/made-by";
import { AskClient } from "./ask-client";
import { EmptyState } from "@/components/empty-state";

export const metadata: Metadata = { title: "Ask" };

export default async function AskPage({ searchParams }: PageProps<"/ask">) {
  const me = await getMe();
  const q = (await searchParams).q;
  // ?q= fills the box (from an area's "Ask about this"); it is never sent without the user pressing Ask
  const initial = typeof q === "string" ? q.slice(0, 500) : "";
  return (
    <>
      <PageHeader
        title="Ask"
        description={
          <>
            Questions are answered only from approved sources. Every sentence is checked twice: by code (citations and numbers) and by a second model (meaning).
            <MadeBy agents={["ask", "verifier"]} linkable={can(me, "manage_users")} className="mt-2" />
          </>
        }
      />
      {can(me, "ask") ? (
        <AskClient initialQuestion={initial} />
      ) : (
        <EmptyState icon={Lock} title="Asking is not part of your role">
          Your role ({me.role}) can read alerts and digests. Ask an administrator for the &lsquo;ask&rsquo; permission.
        </EmptyState>
      )}
    </>
  );
}
