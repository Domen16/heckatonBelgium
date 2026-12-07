import type { Metadata } from "next";
import Link from "next/link";
import { notFound, redirect } from "next/navigation";
import { BellRing, FileText, Network } from "lucide-react";
import { api, toResult, unwrap } from "@/lib/api/server";
import type { ChangeDetail } from "@/lib/api/models";
import { ErrorPanel } from "@/components/error-panel";
import { SeverityBadge } from "@/components/severity-badge";
import { Button } from "@/components/ui/button";
import { groupStyle } from "@/components/graph/kinds";
import { ArticleHeader, ArticleLayout, Infobox, Section } from "@/components/wiki/article";
import { fmtNumber } from "@/lib/domain/overview";
import { wikiHref } from "@/lib/wiki-links";
import { fmtDate, fmtRange } from "@/lib/format";

const load = (cid: number) => toResult(() => unwrap<ChangeDetail>(api().GET("/changes/{cid}", { params: { path: { cid } } })));

export async function generateMetadata({ params }: PageProps<"/wiki/alert/[id]">): Promise<Metadata> {
  const cid = Number((await params).id);
  const r = Number.isInteger(cid) && cid > 0 ? await load(cid) : null;
  return { title: r?.ok ? `${r.data.title ?? "Alert"} · Wiki` : "Alert · Wiki" };
}

export default async function AlertPage({ params }: PageProps<"/wiki/alert/[id]">) {
  const cid = Number((await params).id);
  if (!Number.isInteger(cid) || cid <= 0) notFound();
  const r = await load(cid);
  if (!r.ok && r.status === 404) notFound();
  if (!r.ok) return <ErrorPanel title="Could not load this alert" message={r.message} />;
  const c = r.data;
  if (c.id !== cid) redirect(wikiHref.alert(c.id)); // corrected: open the current version
  const v = (x: number | null) => (x == null ? null : `${fmtNumber(Number(x))}${c.unit ? ` ${c.unit}` : ""}`);
  const day = c.happened_from?.slice(0, 10);

  return (
    <article>
      <ArticleHeader
        icon={BellRing}
        color="var(--kind-event)"
        title={c.title ?? c.summary ?? `Alert #${c.id}`}
        subtitle={<span className="inline-flex flex-wrap items-center gap-1.5">Alert · {c.rule.replace(/_/g, " ")} <SeverityBadge severity={c.severity} /></span>}
        back={{ href: "/wiki?tab=alerts", label: "Alerts" }}
      />
      <ArticleLayout
        infobox={
          <Infobox
            title="Alert"
            items={[
              ["Severity", <SeverityBadge key="s" severity={c.severity} />],
              ["Rule", c.rule.replace(/_/g, " ")],
              ["When", c.happened_from ? fmtRange(c.happened_from, c.happened_to) : null],
              ["Detected", fmtDate(c.detected_at)],
              ["Value", v(c.new_value)],
              ["Before", v(c.old_value)],
              ["Publisher", c.publisher],
              ["Products", c.products?.length ? c.products.join(", ") : null],
              ["Regions", c.regions?.length ? c.regions.join(", ") : null],
            ]}
          >
            {day && (
              <Button size="sm" variant="outline" asChild>
                <Link href={`/overview?day=${day}&alert=${c.id}`}>Open on the overview</Link>
              </Button>
            )}
          </Infobox>
        }
      >
        {c.summary && <p className="text-[0.95rem] leading-relaxed">{c.summary}</p>}
        {c.supersedes && (
          <p className="rounded-md border border-warning/40 bg-warning/10 px-3 py-2 text-sm">
            This corrects an earlier version{c.correction_reason ? `: ${c.correction_reason}` : "."}
          </p>
        )}

        {c.entities.length > 0 && (
          <Section id="about" title="About" icon={Network} count={c.entities.length}>
            <ul className="flex flex-wrap gap-1.5">
              {c.entities.map((e) => {
                const g = groupStyle(e.kind);
                const Icon = g.icon;
                return (
                  <li key={e.id}>
                    <Link href={wikiHref.entity(e.id)} className="inline-flex items-center gap-1.5 rounded-md border bg-surface px-2 py-0.5 text-sm hover:border-primary/50 hover:bg-accent">
                      <Icon className="size-3.5" style={{ color: `var(--kind-${g.key})` }} aria-hidden /> {e.name}
                    </Link>
                  </li>
                );
              })}
            </ul>
          </Section>
        )}

        <Section id="sources" title="Sources" icon={FileText} count={c.sources.length}>
          <ul className="space-y-1.5 text-sm">
            {c.sources.map((s) => (
              <li key={s.id}>
                <Link href={wikiHref.document(s.id)} className="text-primary hover:underline">
                  {s.title ?? s.url ?? `Document #${s.id}`}
                </Link>{" "}
                <span className="text-muted-foreground">
                  · {s.publisher} · {fmtDate(s.published_at ?? s.fetched_at)}
                </span>
              </li>
            ))}
          </ul>
        </Section>
      </ArticleLayout>
    </article>
  );
}
