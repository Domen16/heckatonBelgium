import Link from "next/link";
import type { Severity } from "@/lib/api/models";
import { PillTabs, hrefWith } from "@/components/pill-tabs";
import { severityBar, severityLabel } from "@/components/severity-badge";
import { cn } from "@/lib/utils";

export const SEVERITIES: Severity[] = ["major", "notable", "info"];

export interface FeedFilter {
  unread?: "1";
  severity?: Severity;
}

/** Reads the feed's filters from the URL, ignoring anything unknown. */
export function parseFeedFilter(raw: Record<string, string | string[] | undefined>): FeedFilter {
  return {
    unread: raw.unread === "1" ? "1" : undefined,
    severity: SEVERITIES.includes(raw.severity as Severity) ? (raw.severity as Severity) : undefined,
  };
}

export function FeedFilters({
  filter,
  total,
  counts,
  unread,
}: {
  filter: FeedFilter;
  total: number;
  counts: Record<Severity, number>;
  unread: number;
}) {
  const href = (patch: Partial<Record<keyof FeedFilter, string | undefined>>) => hrefWith("/feed", { ...filter }, patch);
  return (
    <div className="mb-4 flex flex-wrap items-center gap-2">
      <PillTabs
        label="Severity"
        tabs={[
          { href: href({ severity: undefined }), active: !filter.severity, label: "All", count: total },
          ...SEVERITIES.map((s) => ({
            href: href({ severity: s }),
            active: filter.severity === s,
            label: severityLabel(s),
            count: counts[s],
            dot: severityBar(s),
          })),
        ]}
      />
      <div className="ml-auto flex rounded-md border bg-surface p-0.5 text-sm">
        <Segment href={href({ unread: undefined })} active={!filter.unread}>
          All
        </Segment>
        <Segment href={href({ unread: "1" })} active={!!filter.unread}>
          Unread{!filter.unread && unread > 0 ? ` (${unread})` : ""}
        </Segment>
      </div>
    </div>
  );
}

function Segment({ href, active, children }: { href: string; active: boolean; children: React.ReactNode }) {
  return (
    <Link
      href={href}
      aria-current={active ? "true" : undefined}
      className={cn("rounded px-2.5 py-1", active ? "bg-accent font-medium text-accent-foreground" : "text-muted-foreground")}
    >
      {children}
    </Link>
  );
}
