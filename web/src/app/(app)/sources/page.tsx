import type { Metadata } from "next";
import Link from "next/link";
import { Database, Plus, ShieldCheck } from "lucide-react";
import { api, can, getMe, toResult, unwrap } from "@/lib/api/server";
import type { SourceRow, SourceStatus } from "@/lib/api/models";
import { Button } from "@/components/ui/button";
import { PageHeader } from "@/components/page-header";
import { EmptyState } from "@/components/empty-state";
import { ErrorPanel } from "@/components/error-panel";
import { PillTabs } from "@/components/pill-tabs";
import { UnderlineTabs } from "@/components/underline-tabs";
import { CostsView } from "./costs-view";
import { HealthView } from "./health-view";
import { SourceBoard } from "./source-board";

export const metadata: Metadata = { title: "Sources" };

const STATUSES: SourceStatus[] = ["proposed", "approved", "disabled", "rejected"];
const LABEL: Record<SourceStatus, string> = { proposed: "Waiting", approved: "Approved", disabled: "Disabled", rejected: "Rejected" };

export default async function SourcesPage({ searchParams }: PageProps<"/sources">) {
  const sp = await searchParams;
  const raw = sp.status as SourceStatus;
  const status = STATUSES.includes(raw) ? raw : undefined;
  const view = sp.view === "health" || sp.view === "costs" ? sp.view : "registry";
  const [me, r] = await Promise.all([getMe(), view === "registry" ? toResult(() => unwrap<SourceRow[]>(api().GET("/sources"))) : null]);
  const header = (
    <>
      <PageHeader
        title="Sources"
        description="Only approved sources are collected, searched and shown. New sources start as proposed; a different person must approve them (four-eyes)."
        actions={
          can(me, "onboard") && (
            <Button asChild>
              <Link href="/sources/onboard">
                <Plus aria-hidden /> Add a source
              </Link>
            </Button>
          )
        }
      />
      <UnderlineTabs
        label="Sources views"
        tabs={[
          { href: "/sources", label: "Registry", active: view === "registry" },
          { href: "/sources?view=health", label: "Health", active: view === "health" },
          { href: "/sources?view=costs", label: "Costs", active: view === "costs" },
        ]}
      />
    </>
  );
  if (view !== "registry" || !r) {
    return (
      <>
        {header}
        {view === "health" ? <HealthView /> : <CostsView />}
      </>
    );
  }
  if (!r.ok) return <ErrorPanel title="Could not load the source registry" message={r.message} />;

  const sources = r.data;
  const count = (s: SourceStatus) => sources.filter((x) => x.status === s).length;
  const shown = status ? sources.filter((s) => s.status === status) : sources;
  const waiting = count("proposed");
  const approvedList = sources.filter((s) => s.status === "approved");
  const sched = (k: string) => approvedList.filter((s) => s.schedule === k).length;
  const tiles: [string, string, string][] = [
    ["Approved", String(count("approved")), "collected, searched and shown"],
    ["Waiting for approval", String(waiting), waiting ? "a different person must approve" : "nothing waiting"],
    ["Disabled or rejected", String(count("disabled") + count("rejected")), "kept, never collected"],
    ["Schedule of approved", `${sched("hourly")} · ${sched("daily")} · ${sched("weekly")} · ${sched("manual")}`, "hourly · daily · weekly · manual"],
  ];

  return (
    <div data-full>
      {header}

      <div className="mb-4 grid grid-cols-2 gap-3 lg:grid-cols-4">
        {tiles.map(([label, value, sub]) => (
          <div key={label} className="rounded-lg border bg-card p-4 shadow-xs">
            <p className="text-xs font-medium text-muted-foreground">{label}</p>
            <p className="mt-1 text-2xl font-semibold tracking-tight tabular-nums">{value}</p>
            <p className="mt-1 text-xs text-muted-foreground">{sub}</p>
          </div>
        ))}
      </div>

      {waiting > 0 && can(me, "approve") && !status && (
        <Link
          href="/sources?status=proposed"
          className="mb-4 flex items-center gap-2 rounded-lg border border-warning/30 bg-warning-soft px-4 py-2.5 text-sm text-warning hover:underline"
        >
          <ShieldCheck className="size-4" aria-hidden />
          {waiting} source{waiting === 1 ? " is" : "s are"} waiting for your approval
        </Link>
      )}

      <PillTabs
        label="Status"
        className="mb-4"
        tabs={[
          { href: "/sources", active: !status, label: "All", count: sources.length },
          ...STATUSES.map((s) => ({ href: `/sources?status=${s}`, active: status === s, label: LABEL[s], count: count(s) })),
        ]}
      />

      {shown.length === 0 ? (
        <EmptyState icon={Database} title="No sources here" />
      ) : (
        <SourceBoard sources={shown} />
      )}
    </div>
  );
}
