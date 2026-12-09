import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { AskScreen } from "../ask-screen";

export const metadata: Metadata = { title: "Ask" };

/** One saved conversation: its turns, with the box at the bottom for follow-ups. */
export default async function AskConversationPage({ params }: { params: Promise<{ id: string }> }) {
  const id = Number((await params).id);
  if (!Number.isInteger(id) || id <= 0) notFound();
  return <AskScreen conversationId={id} />;
}
