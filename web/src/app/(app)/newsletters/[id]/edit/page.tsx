import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { api, toResult, unwrap } from "@/lib/api/server";
import type { Newsletter } from "@/lib/api/models";
import { BackLink } from "@/components/back-link";
import { ErrorPanel } from "@/components/error-panel";
import { PageHeader } from "@/components/page-header";
import { NewsletterForm } from "../../newsletter-form";

export const metadata: Metadata = { title: "Edit newsletter" };

export default async function EditNewsletterPage({ params }: PageProps<"/newsletters/[id]/edit">) {
  const nid = Number((await params).id);
  if (!Number.isInteger(nid) || nid <= 0) notFound();
  const r = await toResult(() => unwrap<Newsletter>(api().GET("/newsletters/{nid}", { params: { path: { nid } } })));
  if (!r.ok && r.status === 404) notFound();
  if (!r.ok) return <ErrorPanel title="Could not load this newsletter" message={r.message} />;
  return (
    <>
      <BackLink href={`/newsletters/${nid}`}>{r.data.title}</BackLink>
      <PageHeader title="Edit newsletter" />
      <NewsletterForm newsletter={r.data} />
    </>
  );
}
