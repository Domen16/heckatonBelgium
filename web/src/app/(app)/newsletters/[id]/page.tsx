import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { Pencil } from "lucide-react";
import { api, toResult, unwrap } from "@/lib/api/server";
import type { Newsletter, NewsletterIssueSummary } from "@/lib/api/models";
import { fmtDate, fmtDateTime, fmtUsd } from "@/lib/format";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { BackLink } from "@/components/back-link";
import { ErrorPanel } from "@/components/error-panel";
import { PageHeader } from "@/components/page-header";
import { Panel } from "@/components/panel";
import { schedule } from "../schedule";
import { IssueButtons, DeleteNewsletter } from "./buttons";

export async function generateMetadata({ params }: PageProps<"/newsletters/[id]">): Promise<Metadata> {
  return { title: `Newsletter #${(await params).id}` };
}

export default async function NewsletterPage({ params }: PageProps<"/newsletters/[id]">) {
  const nid = Number((await params).id);
  if (!Number.isInteger(nid) || nid <= 0) notFound();
  const r = await toResult(async () => {
    const [n, issues] = await Promise.all([
      unwrap<Newsletter>(api().GET("/newsletters/{nid}", { params: { path: { nid } } })),
      unwrap<NewsletterIssueSummary[]>(api().GET("/newsletters/{nid}/issues", { params: { path: { nid } } })),
    ]);
    return { n, issues };
  });
  if (!r.ok && r.status === 404) notFound();
  if (!r.ok) return <ErrorPanel title="Could not load this newsletter" message={r.message} />;
  const { n, issues } = r.data;

  return (
    <>
      <BackLink href="/newsletters">Newsletters</BackLink>
      <PageHeader
        title={
          <span className="flex items-center gap-2">
            {n.title} {!n.active && <Badge variant="secondary">paused</Badge>}
          </span>
        }
        description={schedule(n)}
        actions={
          <>
            <Button variant="outline" asChild>
              <Link href={`/newsletters/${n.id}/edit`}>
                <Pencil aria-hidden /> Edit
              </Link>
            </Button>
            <DeleteNewsletter id={n.id} />
          </>
        }
      />
      <div className="grid gap-4 lg:grid-cols-[1fr_1.2fr]">
        <Panel title="Sections" hint="One prompt each, answered from the knowledge base for every issue.">
          {n.intro && <p className="mb-3 text-sm text-muted-foreground">{n.intro}</p>}
          <ol className="space-y-3">
            {n.sections.map((s, i) => (
              <li key={s.id} className="text-sm">
                <p className="font-medium">
                  {i + 1}. {s.title}
                </p>
                <p className="text-muted-foreground">&ldquo;{s.prompt}&rdquo;</p>
              </li>
            ))}
          </ol>
          <div className="mt-4 border-t pt-4">
            <IssueButtons id={n.id} channel={n.channel} />
          </div>
        </Panel>

        <Panel title="Issues" hint="Each issue keeps what the agent wrote, what the checks removed and what it cost.">
          {issues.length === 0 ? (
            <p className="text-sm text-muted-foreground">No issue yet. Press Preview to see what this newsletter would say now.</p>
          ) : (
            <ul className="divide-y">
              {issues.map((i) => (
                <li key={i.id}>
                  <Link href={`/newsletters/issues/${i.id}`} className="flex items-center gap-3 py-2 text-sm hover:text-primary">
                    <span className="flex-1">
                      <span className="font-medium">{fmtDate(i.period_from)} to {fmtDate(i.period_to)}</span>
                      <span className="block text-xs text-muted-foreground">
                        written {fmtDateTime(i.created_at)} · {i.trigger === "schedule" ? "scheduled" : "by hand"} ·{" "}
                        {i.sections - i.empty_sections}/{i.sections} sections with news · {fmtUsd(i.cost_usd)}
                      </span>
                    </span>
                    {i.sent_at ? (
                      <Badge variant="outline">sent</Badge>
                    ) : i.delivery?.status && i.delivery.status !== "sent" ? (
                      <Badge variant="destructive">{i.delivery.status}</Badge>
                    ) : (
                      <Badge variant="secondary">preview</Badge>
                    )}
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </Panel>
      </div>
    </>
  );
}
