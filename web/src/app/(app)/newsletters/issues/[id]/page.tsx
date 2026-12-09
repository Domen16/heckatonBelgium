import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { ExternalLink } from "lucide-react";
import { api, toResult, unwrap } from "@/lib/api/server";
import type { NewsletterIssue } from "@/lib/api/models";
import { fmtDate, fmtDateTime, fmtUsd } from "@/lib/format";
import { Badge } from "@/components/ui/badge";
import { BackLink } from "@/components/back-link";
import { ErrorPanel } from "@/components/error-panel";
import { PageHeader } from "@/components/page-header";
import { Panel } from "@/components/panel";
import { VerifiedSentence } from "@/components/evidence/verified-sentence";
import { RemovedAudit } from "@/components/evidence/removed-audit";
import { SendIssue } from "./send-issue";

export async function generateMetadata({ params }: PageProps<"/newsletters/issues/[id]">): Promise<Metadata> {
  return { title: `Newsletter issue #${(await params).id}` };
}

const SEVERITY: Record<string, string> = { major: "text-danger", notable: "text-warning", info: "text-muted-foreground" };

export default async function IssuePage({ params }: PageProps<"/newsletters/issues/[id]">) {
  const iid = Number((await params).id);
  if (!Number.isInteger(iid) || iid <= 0) notFound();
  const r = await toResult(() => unwrap<NewsletterIssue>(api().GET("/newsletter-issues/{iid}", { params: { path: { iid } } })));
  if (!r.ok && r.status === 404) notFound();
  if (!r.ok) return <ErrorPanel title="Could not load this issue" message={r.message} />;
  const i = r.data;
  const status = i.sent_at ? `sent ${fmtDateTime(i.sent_at)}` : i.delivery?.status ? `not sent: ${i.delivery.status}` : "preview, not sent";

  return (
    <>
      <BackLink href={`/newsletters/${i.newsletter_id}`}>{i.newsletter.title}</BackLink>
      <PageHeader
        title={i.title}
        description={`${fmtDate(i.period_from)} to ${fmtDate(i.period_to)} · ${status} · ${fmtUsd(i.cost_usd)}`}
        actions={i.newsletter.channel !== "log" && <SendIssue issueId={i.id} newsletterId={i.newsletter_id} sent={!!i.sent_at} />}
      />
      {i.delivery?.detail && !i.sent_at && <p className="-mt-3 mb-4 text-xs text-muted-foreground">{i.delivery.detail}</p>}
      <div className="space-y-4">
        {i.sections.map((s, n) => (
          <Panel key={n} title={s.title} hint={<>&ldquo;{s.prompt}&rdquo;</>}>
            {s.empty && <p className="text-sm text-muted-foreground">Nothing new in this period from the approved sources.</p>}
            {s.sentences.length > 0 && (
              <div className="space-y-2 text-sm">
                {s.sentences.map((x, k) => (
                  <VerifiedSentence key={k} sentence={x} />
                ))}
              </div>
            )}
            {!!s.alerts?.length && (
              <div className="mt-4">
                <p className="mb-1.5 text-xs font-semibold tracking-wide text-muted-foreground uppercase">New this period</p>
                <ul className="space-y-2 text-sm">
                  {s.alerts.map((a) => (
                    <li key={a.change_id}>
                      <span className={`mr-1.5 text-[11px] font-semibold uppercase ${SEVERITY[a.severity] ?? ""}`}>{a.severity}</span>
                      {a.text}
                      {a.links.map((l) => (
                        <a key={l.url} href={l.url} target="_blank" rel="noreferrer" className="ml-1.5 inline-flex items-center gap-0.5 text-xs text-primary hover:underline">
                          {l.label} <ExternalLink className="size-3" aria-hidden />
                        </a>
                      ))}
                    </li>
                  ))}
                </ul>
              </div>
            )}
            <div className="mt-3 flex flex-wrap items-center gap-3 border-t pt-2">
              <RemovedAudit removed={s.removed} />
              <span className="ml-auto flex flex-wrap gap-1">
                {s.tools.map((t) => (
                  <Badge key={t} variant="outline" className="font-mono text-[10px]">
                    {t}
                  </Badge>
                ))}
              </span>
            </div>
          </Panel>
        ))}
        <Panel title="The email as sent" hint="Exactly what lands in the inbox.">
          <iframe title="Email preview" srcDoc={i.html} sandbox="" className="h-[640px] w-full rounded border bg-white" />
        </Panel>
      </div>
    </>
  );
}
