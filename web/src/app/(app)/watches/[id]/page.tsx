import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { api, toResult, unwrap } from "@/lib/api/server";
import type { Watch } from "@/lib/api/models";
import { BackLink } from "@/components/back-link";
import { ErrorPanel } from "@/components/error-panel";
import { PageHeader } from "@/components/page-header";
import { WatchForm } from "../watch-form";
import { watchFormData } from "../data";

export const metadata: Metadata = { title: "Edit watch" };

export default async function EditWatchPage({ params }: PageProps<"/watches/[id]">) {
  const wid = Number((await params).id);
  if (!Number.isInteger(wid)) notFound();
  // the API has no GET /watches/{id}; the list is small and already the user's own
  const r = await toResult(() => Promise.all([watchFormData(), unwrap<Watch[]>(api().GET("/watches"))]));
  if (!r.ok) return <ErrorPanel title="Could not load this watch" message={r.message} />;
  const [data, watches] = r.data;
  const watch = watches.find((w) => w.id === wid);
  if (!watch) notFound();

  return (
    <>
      <BackLink href="/watches">Watches</BackLink>
      <PageHeader title={`Edit: ${watch.name}`} description="Changes apply to new alerts and also pick up existing ones that now match." />
      <WatchForm {...data} watch={watch} />
    </>
  );
}
