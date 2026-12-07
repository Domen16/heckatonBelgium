import { Bot, ShieldCheck, TriangleAlert } from "lucide-react";
import type { OnboardingReport as Report } from "@/lib/api/models";
import { Panel } from "@/components/panel";
import { DefinitionList } from "@/components/definition-list";
import { ExternalLink } from "@/components/external-link";
import { fmtDateTime } from "@/lib/format";
import { cn } from "@/lib/utils";

/** What the onboarding agent found: advice for the approver, not part of what is approved. */
export function OnboardingReport({ report: rep }: { report: Report }) {
  const checked = `Checked by ${rep.checked_by ?? "the onboarding agent"}${rep.checked_at ? `, ${fmtDateTime(rep.checked_at)}` : ""}.`;
  return (
    <Panel title="Onboarding report" icon={Bot} hint={`${checked} Advice for the approver; not part of what is approved.`}>
      <DefinitionList
        items={[
          ["Detected type", rep.detected_type],
          ["Feed title", rep.feed_title],
          ["Items in feed", rep.items_in_feed != null ? String(rep.items_in_feed) : null],
          [
            "robots.txt",
            rep.robots && (
              <span className={cn("inline-flex items-center gap-1", rep.robots === "allowed" ? "text-success" : "text-warning")}>
                <ShieldCheck className="size-3.5" aria-hidden /> {rep.robots}
              </span>
            ),
          ],
          ["Article text", rep.content_selector_choice],
        ]}
      />
      {!!rep.warnings?.length && (
        <ul className="mt-3 space-y-1.5">
          {rep.warnings.map((w, i) => (
            <li key={i} className="flex gap-2 rounded-md bg-warning-soft px-3 py-2 text-sm text-warning">
              <TriangleAlert className="mt-0.5 size-4 shrink-0" aria-hidden /> {w}
            </li>
          ))}
        </ul>
      )}
      {!!rep.terms_links?.length && (
        <Section label="Terms to read before approving">
          <ul className="space-y-0.5 text-sm">
            {rep.terms_links.map((t) => (
              <li key={t.url}>
                <ExternalLink href={t.url}>{t.text || t.url}</ExternalLink>
              </li>
            ))}
          </ul>
        </Section>
      )}
      {!!rep.preview?.length && (
        <Section label="Preview: what the collector would store">
          <ul className="space-y-1">
            {rep.preview.map((p, i) => (
              <li key={i} className="rounded bg-muted px-2 py-1 font-mono text-xs break-all">
                {p}
              </li>
            ))}
          </ul>
        </Section>
      )}
    </Panel>
  );
}

function Section({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="mt-3">
      <p className="mb-1 text-xs font-medium text-muted-foreground">{label}</p>
      {children}
    </div>
  );
}
