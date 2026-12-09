import type { Metadata } from "next";
import { AskScreen } from "./ask-screen";

export const metadata: Metadata = { title: "Ask" };

export default async function AskPage({ searchParams }: PageProps<"/ask">) {
  const q = (await searchParams).q;
  // ?q= fills the box (from an area's "Ask about this"); it is never sent without the user pressing Ask
  const initial = typeof q === "string" ? q.slice(0, 500) : "";
  return <AskScreen initialQuestion={initial} />;
}
