import type { Metadata } from "next";
import Link from "next/link";
import { Database, Newspaper } from "lucide-react";
import { OFFICIAL_GROUPS } from "@/lib/official-sources";
import { PageHeader } from "@/components/page-header";
import { Panel } from "@/components/panel";
import { ErrorPanel } from "@/components/error-panel";
import { loadOfficial } from "@/components/official/data";
import { DocLine, PublisherCard, publisherState, type PublisherState } from "@/components/official/parts";

export const metadata: Metadata = { title: "Official sources" };

export default async function OfficialSourcesPage() {
  const data = await loadOfficial(4);
  const all = OFFICIAL_GROUPS.flatMap((g) => g.publishers.map((p) => publisherState(p, data.status)));
  const count = (s: PublisherState) => all.filter((x) => x === s).length;
  const recent = data.recent30;

  return (
    <div data-full>
      <PageHeader
        title="Official sources"
        description="The newsletters and press releases our Challenge 1 mentors named: European bodies, regulators, DSOs, TSOs and Fluxys. Newest first; each item opens its page with the facts checked against the text."
        actions={
          <Link href="/sources" className="inline-flex items-center gap-1.5 rounded-md border px-3 py-1.5 text-sm hover:bg-accent">
            <Database className="size-4" aria-hidden /> All sources
          </Link>
        }
      />
      {data.sourcesError && <ErrorPanel title="Could not load source statuses" message={data.sourcesError} />}

      <dl className="mb-4 grid grid-cols-2 gap-3 md:grid-cols-4">
        {[
          { label: "Publishers named", value: all.length, sub: `${OFFICIAL_GROUPS.length} groups` },
          { label: "Collecting", value: count("collecting"), sub: `${recent} items in the last 30 days` },
          { label: "Waiting for approval", value: count("waiting"), sub: "tested, need an approver" },
          { label: "Not collectable", value: count("blocked") + count("off"), sub: "site refuses or has nothing to read" },
        ].map((k) => (
          <div key={k.label} className="rounded-lg border bg-card p-3.5 shadow-xs">
            <dt className="text-xs text-muted-foreground">{k.label}</dt>
            <dd className="mt-1 text-2xl font-semibold tabular-nums">{k.value}</dd>
            <dd className="text-xs text-muted-foreground">{k.sub}</dd>
          </div>
        ))}
      </dl>

      <nav aria-label="Groups" className="mb-4 flex flex-wrap gap-2">
        {OFFICIAL_GROUPS.map((g) => (
          <a key={g.key} href={`#${g.key}`} className="inline-flex items-center gap-1.5 rounded-full border bg-card px-3 py-1 text-sm hover:bg-accent">
            <g.icon className="size-3.5 text-primary" aria-hidden /> {g.label}
            <span className="text-xs text-muted-foreground tabular-nums">{g.publishers.length}</span>
          </a>
        ))}
      </nav>

      <div className="grid items-start gap-4 xl:grid-cols-[minmax(0,1fr)_22rem]">
        <div className="space-y-6">
          {OFFICIAL_GROUPS.map((g) => (
            <section key={g.key} id={g.key} className="scroll-mt-20">
              <h2 className="flex items-center gap-2 text-lg font-semibold">
                <g.icon className="size-5 text-primary" aria-hidden /> {g.label}
              </h2>
              <p className="mb-3 text-sm text-muted-foreground">{g.blurb}</p>
              <ul className="grid gap-3 md:grid-cols-2 2xl:grid-cols-3">
                {g.publishers.map((p) => (
                  <PublisherCard
                    key={p.name}
                    p={p}
                    state={publisherState(p, data.status)}
                    docs={p.registry.flatMap((id) => data.docs.get(id) ?? []).sort((a, b) =>
                      (b.published_at ?? b.fetched_at).localeCompare(a.published_at ?? a.fetched_at),
                    )}
                  />
                ))}
              </ul>
            </section>
          ))}
        </div>
        <Panel title="Latest from official sources" icon={Newspaper} hint="Across every group, newest first." className="xl:sticky xl:top-20">
          {data.latest.length ? (
            <ul className="divide-y">
              {data.latest.slice(0, 12).map((d) => (
                <DocLine key={d.id} d={d} showPublisher />
              ))}
            </ul>
          ) : (
            <p className="text-sm text-muted-foreground">Nothing collected yet.</p>
          )}
        </Panel>
      </div>
    </div>
  );
}
