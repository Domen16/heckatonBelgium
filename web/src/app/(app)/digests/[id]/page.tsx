import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { api, toResult, unwrap } from "@/lib/api/server";
import type { Digest } from "@/lib/api/models";
import { BackLink } from "@/components/back-link";
import { ErrorPanel } from "@/components/error-panel";
import { Panel } from "@/components/panel";
import { RemovedAudit } from "@/components/evidence/removed-audit";
import { DigestHeader } from "./digest-header";
import { DigestSections } from "./digest-sections";
import { DigestSources } from "./digest-sources";
import { LegacyMarkdown } from "./legacy-markdown";

export async function generateMetadata({ params }: PageProps<"/digests/[id]">): Promise<Metadata> {
  return { title: `Digest #${(await params).id}` };
}

export default async function DigestPage({ params }: PageProps<"/digests/[id]">) {
  const did = Number((await params).id);
  if (!Number.isInteger(did) || did <= 0) notFound();
  const r = await toResult(() => unwrap<Digest>(api().GET("/digests/{did}", { params: { path: { did } } })));
  if (!r.ok && r.status === 404) notFound();
  if (!r.ok) return <ErrorPanel title="Could not load this digest" message={r.message} />;
  const d = r.data;

  return (
    <>
      <BackLink href="/digests">All digests</BackLink>
      <DigestHeader d={d} />
      {d.sentences?.length ? (
        <>
          <DigestSections d={d} />
          <div className="mt-4 space-y-4">
            <Panel className="py-3">
              <RemovedAudit removed={d.removed ?? []} />
            </Panel>
            <DigestSources d={d} />
          </div>
        </>
      ) : (
        <LegacyMarkdown markdown={d.markdown} />
      )}
    </>
  );
}
