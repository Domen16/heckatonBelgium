import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { Database, FileText, History, Settings2 } from "lucide-react";
import { api, toResult, unwrap } from "@/lib/api/server";
import type { DocumentRow, SourceDetail } from "@/lib/api/models";
import { ErrorPanel } from "@/components/error-panel";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import { ArticleHeader, ArticleLayout, Infobox, Muted, OriginalLink, Section } from "@/components/wiki/article";
import { wikiHref } from "@/lib/wiki-links";
import { fmtDate, fmtDateTime } from "@/lib/format";

const load = (sid: number) => toResult(() => unwrap<SourceDetail>(api().GET("/sources/{sid}", { params: { path: { sid } } })));

export async function generateMetadata({ params }: PageProps<"/wiki/source/[id]">): Promise<Metadata> {
  const sid = Number((await params).id);
  const r = Number.isInteger(sid) && sid > 0 ? await load(sid) : null;
  return { title: r?.ok ? `${r.data.name} · Source · Wiki` : "Source · Wiki" };
}

export default async function SourcePage({ params }: PageProps<"/wiki/source/[id]">) {
  const sid = Number((await params).id);
  if (!Number.isInteger(sid) || sid <= 0) notFound();
  const [r, docs] = await Promise.all([
    load(sid),
    toResult(() => unwrap<DocumentRow[]>(api().GET("/documents", { params: { query: { registry_id: sid, limit: 100 } } }))),
  ]);
  if (!r.ok && r.status === 404) notFound();
  if (!r.ok) return <ErrorPanel title="Could not load this source" message={r.message} />;
  const s = r.data;
  const lastRun = s.runs[0];

  return (
    <article>
      <ArticleHeader icon={Database} title={s.name} subtitle={<>Source · {s.publisher} · {s.type} · collected {s.schedule}</>} back={{ href: "/wiki?tab=sources", label: "Sources" }} />
      <ArticleLayout
        infobox={
          <Infobox
            title={s.name}
            items={[
              ["Status", <StatusBadge key="s" status={s.status} />],
              ["Publisher", s.publisher],
              ["Type", s.type],
              ["Schedule", s.schedule],
              ["Owner", s.owner],
              ["Domains", s.allowed_domains.join(", ")],
              ["Terms checked", s.terms_checked_on ? fmtDate(s.terms_checked_on) : null],
              ["Last run", lastRun ? `${fmtDateTime(lastRun.started_at)} (${lastRun.status})` : null],
              ["Documents", docs.ok ? String(docs.data.length) + (docs.data.length === 100 ? "+" : "") : null],
            ]}
          >
            <OriginalLink url={s.start_url}>Start page</OriginalLink>
            <Button size="sm" variant="outline" asChild>
              <Link href={`/sources/${s.id}`}>
                <Settings2 aria-hidden /> Manage
              </Link>
            </Button>
          </Infobox>
        }
      >
        {s.legal_notes && <p className="text-sm leading-relaxed">{s.legal_notes}</p>}

        <Section wide id="documents" title="Documents from it" icon={FileText} count={docs.ok ? docs.data.length : undefined}>
          {!docs.ok ? (
            <ErrorPanel message={docs.message} />
          ) : docs.data.length ? (
            <ul className="divide-y rounded-lg border bg-card shadow-xs">
              {docs.data.map((d) => (
                <li key={d.id}>
                  <Link href={wikiHref.document(d.id)} className="flex items-baseline gap-3 px-3 py-2 text-sm hover:bg-accent">
                    <span className="w-24 shrink-0 text-xs text-muted-foreground tabular-nums">{fmtDate(d.published_at ?? d.fetched_at)}</span>
                    <span className="min-w-0 flex-1 truncate">{d.title ?? d.url}</span>
                  </Link>
                </li>
              ))}
            </ul>
          ) : (
            <Muted>{s.status === "approved" ? "No text documents yet (data sources store values, see Markets)." : "Nothing is collected until the source is approved."}</Muted>
          )}
        </Section>

        <Section id="history" title="Approval history" icon={History}>
          <ul className="space-y-1.5 text-sm">
            {s.history.map((h, i) => (
              <li key={i}>
                <span className="text-muted-foreground">{fmtDateTime(h.at)}</span> · {h.actor}: {h.old_status ?? "new"} → <span className="font-medium">{h.new_status}</span>
                {h.reason && <span className="text-muted-foreground"> · {h.reason}</span>}
              </li>
            ))}
          </ul>
        </Section>
      </ArticleLayout>
    </article>
  );
}
