import type { Metadata } from "next";
import { redirect } from "next/navigation";
import { FileText } from "lucide-react";
import { api, toResult, unwrap } from "@/lib/api/server";
import type { ReportSummary } from "@/lib/api/models";
import { EmptyState } from "@/components/empty-state";
import { ErrorPanel } from "@/components/error-panel";
import { PageHeader } from "@/components/page-header";

export const metadata: Metadata = { title: "Reports" };

/** Reports opens on the newest edition. */
export default async function ReportsPage() {
  const r = await toResult(() => unwrap<{ reports: ReportSummary[]; note: string | null }>(api().GET("/reports", { params: { query: { limit: 1 } } })));
  if (!r.ok) return <ErrorPanel title="Could not load reports" message={r.message} />;
  const latest = r.data.reports[0];
  if (latest) redirect(`/reports/${latest.id}`);
  return (
    <div data-full>
      <PageHeader title="Reports" description="Numbered weekly intelligence reports, built by the Reporting agent from verified cards." />
      <EmptyState icon={FileText} title="No report yet">
        {r.data.note ?? "The daily pipeline builds one edition a week."}
      </EmptyState>
    </div>
  );
}
