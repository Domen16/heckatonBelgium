import type { Metadata } from "next";
import { BookOpenText } from "lucide-react";
import { api, can, getMe, toResult, unwrap } from "@/lib/api/server";
import type { DigestSummary, Watch } from "@/lib/api/models";
import { PageHeader } from "@/components/page-header";
import { MadeBy } from "@/components/agents/made-by";
import { Panel } from "@/components/panel";
import { EmptyState } from "@/components/empty-state";
import { ErrorPanel } from "@/components/error-panel";
import { DigestListHeader, DigestRow } from "./digest-row";
import { NewDigest } from "./new-digest";

export const metadata: Metadata = { title: "Digests" };

export default async function DigestsPage() {
  const [me, r] = await Promise.all([
    getMe(),
    toResult(() => Promise.all([unwrap<DigestSummary[]>(api().GET("/digests")), unwrap<Watch[]>(api().GET("/watches"))])),
  ]);
  if (!r.ok) return <ErrorPanel title="Could not load your digests" message={r.message} />;
  const [digests, watches] = r.data;
  const watchName = new Map(watches.map((w) => [w.id, w.name]));
  const active = watches.filter((w) => w.active);
  const canWrite = can(me, "ask");

  return (
    <div data-full>
      <PageHeader
        title="Digests"
        description={
          <>
            One-page briefings per watch. A model writes them; code picks the evidence, and every sentence is checked.
            <MadeBy agents={["digest", "verifier"]} linkable={can(me, "manage_users")} className="mt-2" />
          </>
        }
      />

      {canWrite && (
        <Panel title="New digest" className="mb-6">
          <NewDigest watches={active.map(({ id, name, timing }) => ({ id, name, timing }))} />
        </Panel>
      )}

      {digests.length === 0 ? (
        <EmptyState icon={BookOpenText} title="No digests yet">
          {canWrite && active.length ? "Write your first one above." : "Digests summarise what your watches found. Once you have a watch, they appear here."}
        </EmptyState>
      ) : (
        <section aria-label="Your digests" className="overflow-hidden rounded-lg border bg-card shadow-xs">
          <DigestListHeader />
          <ul className="divide-y">
            {digests.map((d) => (
              <li key={d.id}>
                <DigestRow d={d} watchName={d.watch_id ? watchName.get(d.watch_id) : undefined} />
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}
