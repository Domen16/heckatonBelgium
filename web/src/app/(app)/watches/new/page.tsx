import type { Metadata } from "next";
import { toResult } from "@/lib/api/server";
import { BackLink } from "@/components/back-link";
import { ErrorPanel } from "@/components/error-panel";
import { PageHeader } from "@/components/page-header";
import { WatchForm } from "../watch-form";
import { watchFormData } from "../data";

export const metadata: Metadata = { title: "New watch" };

export default async function NewWatchPage() {
  const r = await toResult(watchFormData);
  if (!r.ok) return <ErrorPanel title="Could not load the form" message={r.message} />;
  return (
    <>
      <BackLink href="/watches">Watches</BackLink>
      <PageHeader
        title="New watch"
        description="A watch filters the shared change detector for you. Matching alerts that already exist are added to your feed at once."
      />
      <WatchForm {...r.data} />
    </>
  );
}
