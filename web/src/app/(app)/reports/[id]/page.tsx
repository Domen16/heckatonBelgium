import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { Download } from "lucide-react";
import { api, can, getMe, toResult, unwrap } from "@/lib/api/server";
import type { RecommendationsResponse, Report, ReportSummary } from "@/lib/api/models";
import { Button } from "@/components/ui/button";
import { ErrorPanel } from "@/components/error-panel";
import { PageHeader } from "@/components/page-header";
import { PillTabs } from "@/components/pill-tabs";
import { fmtDate } from "@/lib/format";
import { MadeBy } from "@/components/agents/made-by";
import { ReportView } from "../report-view";

export const metadata: Metadata = { title: "Report" };

export default async function ReportPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  if (!/^\d+$/.test(id)) notFound();
  const [me, rep, list, reg] = await Promise.all([
    getMe(),
    toResult(() => unwrap<Report>(api().GET("/reports/{rid}", { params: { path: { rid: Number(id) } } }))),
    toResult(() => unwrap<{ reports: ReportSummary[] }>(api().GET("/reports", { params: { query: { limit: 12 } } }))),
    toResult(() => unwrap<RecommendationsResponse>(api().GET("/recommendations", { params: { query: { supported: true } } }))),
  ]);
  if (!rep.ok) return <ErrorPanel title="Could not load this report" message={rep.message} />;
  const r = rep.data;
  // on the newest edition only: recommendations registered after it was built
  const newest = list.ok && list.data.reports[0]?.id === r.id;
  const inEdition = new Set(r.content.recommendations.map((x) => x.id));
  const later = newest && reg.ok ? reg.data.recommendations.filter((x) => !inEdition.has(x.id)) : [];
  return (
    <div data-full>
      <PageHeader
        title={r.title}
        description={
          <>
            Edition {r.edition} · {fmtDate(r.period_start)} – {fmtDate(r.period_end)} · frozen as built; recommendation statuses are live.
            <MadeBy agents={["report", "strategy"]} linkable={can(me, "manage_users")} className="mt-2" />
          </>
        }
        actions={
          <Button asChild variant="outline" size="sm">
            <a href={`/reports/${r.id}/markdown`}>
              <Download className="size-4" aria-hidden />
              Markdown
            </a>
          </Button>
        }
      />
      {list.ok && list.data.reports.length > 1 && (
        <PillTabs
          label="Editions"
          className="mb-4"
          tabs={list.data.reports.map((x) => ({ href: `/reports/${x.id}`, label: `#${x.edition} ${fmtDate(x.period_end)}`, active: x.id === r.id }))}
        />
      )}
      <ReportView report={r} canEdit={can(me, "read")} later={later} />
    </div>
  );
}
