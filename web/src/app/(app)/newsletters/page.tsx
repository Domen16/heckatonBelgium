import type { Metadata } from "next";
import Link from "next/link";
import { Mail, Plus } from "lucide-react";
import { api, toResult, unwrap } from "@/lib/api/server";
import type { Newsletter } from "@/lib/api/models";
import { fmtDateTime } from "@/lib/format";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { PageHeader } from "@/components/page-header";
import { EmptyState } from "@/components/empty-state";
import { ErrorPanel } from "@/components/error-panel";
import { schedule } from "./schedule";

export const metadata: Metadata = { title: "Newsletters" };

export default async function NewslettersPage() {
  const r = await toResult(() => unwrap<Newsletter[]>(api().GET("/newsletters")));
  if (!r.ok) return <ErrorPanel title="Could not load your newsletters" message={r.message} />;
  const list = r.data;

  return (
    <div data-full>
      <PageHeader
        title="Newsletters"
        description="Build your own newsletter from prompts: each section says what you want to hear about. The agent writes every issue from the knowledge base, with every sentence cited and checked, and emails it to you."
        actions={
          <Button asChild>
            <Link href="/newsletters/new">
              <Plus aria-hidden /> New newsletter
            </Link>
          </Button>
        }
      />
      {list.length === 0 ? (
        <EmptyState icon={Mail} title="No newsletters yet">
          Write a few prompts like &ldquo;Notify me about new CREG consultations&rdquo; and get them answered every week.{" "}
          <Link href="/newsletters/new" className="text-primary underline">
            Build your first newsletter
          </Link>
          .
        </EmptyState>
      ) : (
        <ul className="grid gap-3 md:grid-cols-2">
          {list.map((n) => (
            <li key={n.id}>
              <Link
                href={`/newsletters/${n.id}`}
                className="block rounded-lg border bg-card p-4 shadow-xs transition-colors hover:border-primary/40"
              >
                <div className="flex items-start gap-2">
                  <h2 className="flex-1 font-semibold">{n.title}</h2>
                  {!n.active && <Badge variant="secondary">paused</Badge>}
                </div>
                <p className="mt-0.5 text-xs text-muted-foreground">{schedule(n)}</p>
                <ol className="mt-3 list-decimal space-y-0.5 pl-5 text-sm">
                  {n.sections.map((s) => (
                    <li key={s.id}>{s.title}</li>
                  ))}
                </ol>
                <p className="mt-3 text-xs text-muted-foreground">
                  {n.last_issue_at
                    ? `${n.issues} issue${n.issues === 1 ? "" : "s"}, last ${fmtDateTime(n.last_issue_at)}`
                    : "No issue yet"}
                </p>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
