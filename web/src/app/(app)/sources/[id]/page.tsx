import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { api, getMe, toResult, unwrap } from "@/lib/api/server";
import type { SourceDetail } from "@/lib/api/models";
import { fourEyesBlocks } from "@/lib/domain/sources";
import { BackLink } from "@/components/back-link";
import { ErrorPanel } from "@/components/error-panel";
import { ExternalLink } from "@/components/external-link";
import { StatusBadge } from "@/components/status-badge";
import { ApprovalHistory } from "./approval-history";
import { CollectorRuns } from "./collector-runs";
import { OnboardingReport } from "./onboarding-report";
import { SourceActions } from "./source-actions";
import { SourceSettings } from "./source-settings";

export async function generateMetadata({ params }: PageProps<"/sources/[id]">): Promise<Metadata> {
  return { title: `Source #${(await params).id}` };
}

export default async function SourcePage({ params }: PageProps<"/sources/[id]">) {
  const sid = Number((await params).id);
  if (!Number.isInteger(sid)) notFound();
  const [me, r] = await Promise.all([
    getMe(),
    toResult(() => unwrap<SourceDetail>(api().GET("/sources/{sid}", { params: { path: { sid } } }))),
  ]);
  if (!r.ok && r.status === 404) notFound();
  if (!r.ok) return <ErrorPanel title="Could not load this source" message={r.message} />;
  const s = r.data;

  return (
    <div data-full>
      <BackLink href="/sources">Sources</BackLink>
      <header className="mb-5">
        <div className="flex flex-wrap items-center gap-2">
          <StatusBadge status={s.status} />
          <span className="text-xs text-muted-foreground">
            #{s.id} · {s.publisher} · {s.type.replace("_", " ")}
          </span>
        </div>
        <h1 className="mt-1 font-heading text-2xl font-semibold tracking-tight">{s.name}</h1>
        <ExternalLink href={s.start_url} className="mt-1 text-sm" />
        <div className="mt-4">
          <SourceActions
            id={s.id}
            name={s.name}
            status={s.status}
            permissions={me.permissions}
            fourEyesBlocked={fourEyesBlocks(s, me.username)}
          />
        </div>
      </header>

      <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,1fr)_24rem]">
        <div className="space-y-4">
          {s.onboarding_report && <OnboardingReport report={s.onboarding_report} />}
          <ApprovalHistory history={s.history} />
          <CollectorRuns runs={s.runs} />
        </div>
        <aside className="space-y-4">
          <SourceSettings source={s} />
        </aside>
      </div>
    </div>
  );
}
