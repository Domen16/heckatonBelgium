import Link from "next/link";
import type { DocumentRow, SourceStatus } from "@/lib/api/models";
import type { OfficialPublisher } from "@/lib/official-sources";
import { OFFICIAL_NOTES } from "@/lib/official-sources";
import { ExternalLink } from "@/components/external-link";
import { ToneBadge, type Tone } from "@/components/tone-badge";
import { fmtDate } from "@/lib/format";
import { docDate } from "./data";

export type PublisherState = "collecting" | "waiting" | "blocked" | "off";

const STATE: Record<PublisherState, { label: string; tone: Tone }> = {
  collecting: { label: "Collecting", tone: "success" },
  waiting: { label: "Waiting for approval", tone: "warning" },
  blocked: { label: "Not collectable", tone: "neutral" },
  off: { label: "Not collected", tone: "danger" },
};

/** One publisher's state from its registry rows: any approved row means we collect it. */
export function publisherState(p: OfficialPublisher, status: Map<number, SourceStatus>): PublisherState {
  if (p.blocked && p.registry.length === 0) return "blocked";
  const st = p.registry.map((id) => status.get(id));
  if (st.includes("approved")) return "collecting";
  if (st.includes("proposed")) return "waiting";
  return "off";
}

export function StateBadge({ state }: { state: PublisherState }) {
  return <ToneBadge tone={STATE[state].tone}>{STATE[state].label}</ToneBadge>;
}

/** A document row: title to its wiki page (verified facts, chunks, versions), publisher and date. */
export function DocLine({ d, showPublisher = false }: { d: DocumentRow; showPublisher?: boolean }) {
  return (
    <li className="min-w-0 py-1.5">
      <Link href={`/wiki/doc/${d.id}`} className="line-clamp-2 text-sm font-medium hover:text-primary hover:underline">
        {d.title || d.url}
      </Link>
      <p className="mt-0.5 text-xs text-muted-foreground">
        {showPublisher && <span className="font-medium text-foreground">{d.publisher} · </span>}
        {fmtDate(docDate(d))}
        {d.kind && d.kind !== "news" && <> · {d.kind.replace(/_/g, " ")}</>}
      </p>
    </li>
  );
}

export function PublisherCard({
  p,
  state,
  docs,
}: {
  p: OfficialPublisher;
  state: PublisherState;
  docs: DocumentRow[];
}) {
  const note = OFFICIAL_NOTES[p.name];
  return (
    <li className="flex h-full flex-col rounded-lg border bg-card p-3.5 shadow-xs">
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="min-w-0 flex-1 font-semibold">{p.name}</h3>
        <StateBadge state={state} />
      </div>
      <ExternalLink href={p.url} className="mt-0.5 text-xs">
        {new URL(p.url).hostname.replace(/^www\./, "")}
      </ExternalLink>
      {state === "blocked" ? (
        <p className="mt-2 text-sm text-muted-foreground">{p.blocked}</p>
      ) : docs.length > 0 ? (
        <ul className="mt-2 divide-y">
          {docs.slice(0, 3).map((d) => (
            <DocLine key={d.id} d={d} />
          ))}
        </ul>
      ) : (
        <p className="mt-2 text-sm text-muted-foreground">
          {state === "waiting"
            ? "Proposed and tested; collected once an approver approves it in Sources (four-eyes)."
            : state === "collecting"
              ? "Approved; nothing collected yet. Items appear after the next collector run."
              : "Not collected: the registry row is not active."}
        </p>
      )}
      {note && <p className="mt-auto pt-2 text-xs text-muted-foreground">{note}</p>}
      {p.registry.length > 0 && (
        <p className="mt-auto pt-2 text-xs text-muted-foreground">
          Registry:{" "}
          {p.registry.map((id, i) => (
            <span key={id}>
              {i > 0 && ", "}
              <Link href={`/sources/${id}`} className="hover:underline">
                #{id}
              </Link>
            </span>
          ))}
        </p>
      )}
    </li>
  );
}
