import { notFound } from "next/navigation";
import { Lock } from "lucide-react";
import { api, can, getMe, toResult, unwrap } from "@/lib/api/server";
import { EmptyState } from "@/components/empty-state";
import { MadeBy } from "@/components/agents/made-by";
import { ErrorPanel } from "@/components/error-panel";
import type { AskConversation, AskConversationSummary } from "@/lib/api/models";
import { AskClient } from "./ask-client";

/** Loads the sidebar and (for /ask/[id]) one saved conversation, then hands both to the chat. */
export async function AskScreen({ conversationId = null, initialQuestion = "" }: { conversationId?: number | null; initialQuestion?: string }) {
  const me = await getMe();
  if (!can(me, "ask")) {
    return (
      <EmptyState icon={Lock} title="Asking is not part of your role">
        Your role ({me.role}) can read alerts and digests. Ask an administrator for the &lsquo;ask&rsquo; permission.
      </EmptyState>
    );
  }
  const [list, conv] = await Promise.all([
    toResult(() => unwrap<AskConversationSummary[]>(api().GET("/ask/conversations", {}))),
    conversationId === null
      ? Promise.resolve(null)
      : toResult(() =>
          unwrap<AskConversation>(api().GET("/ask/conversations/{cid}", { params: { path: { cid: conversationId } } })),
        ),
  ]);
  if (conv && !conv.ok) {
    if (conv.status === 404) notFound();
    return <ErrorPanel title="Couldn't open this conversation" message={conv.message} />;
  }
  return (
    <AskClient
      // a new key per conversation: switching chats starts from that chat's saved turns
      key={conversationId ?? "new"}
      conversations={list.ok ? list.data : []}
      conversationId={conversationId}
      title={conv?.ok ? conv.data.title : undefined}
      initialTurns={conv?.ok ? conv.data.turns : []}
      initialQuestion={initialQuestion}
      madeBy={<MadeBy agents={["ask", "verifier"]} linkable={can(me, "manage_users")} className="-mt-2 mb-4" />}
    />
  );
}
