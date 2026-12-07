import Link from "next/link";
import { ExternalLink as LinkIcon } from "lucide-react";
import type { EntityDetail } from "@/lib/api/models";
import type { Article, WikiFact, WikiRef } from "@/lib/domain/wiki";
import { markForEdge } from "@/lib/domain/evidence";
import { VerdictMark } from "@/components/evidence/verdict-mark";
import { groupStyle } from "@/components/graph/kinds";
import { fmtDate } from "@/lib/format";
import { safeHttpUrl } from "@/lib/url";
import { cn } from "@/lib/utils";

/** [3]: jumps to the reference at the bottom of the page. */
export function RefMark({ n }: { n: number | null }) {
  if (!n) return null;
  return (
    <sup className="ml-0.5">
      <a href={`#ref-${n}`} className="text-[0.7rem] font-medium text-primary hover:underline" aria-label={`Reference ${n}`}>
        [{n}]
      </a>
    </sup>
  );
}

/** An entity name inside a sentence: a link to its own page, plain text for the page we are on. */
export function EntityLink({ id, name, self }: { id: number; name: string; self: number }) {
  if (id === self) return <span className="font-semibold">{name}</span>;
  return (
    <Link href={`/wiki/${id}`} className="font-medium text-primary hover:underline">
      {name}
    </Link>
  );
}

/** One verified graph line, read as a sentence: who · does what · to what, its date, reference and ✓. */
export function FactSentence({ fact, d }: { fact: WikiFact; d: EntityDetail }) {
  const e = fact.edge;
  const nameOf = (id: number) => d.neighbours.find((n) => n.id === id)?.name ?? `#${id}`;
  const date = e.happened_at ?? e.published_at;
  return (
    <li className="leading-relaxed">
      <EntityLink id={e.source} name={nameOf(e.source)} self={d.id} /> {e.predicate.replace(/_/g, " ")}{" "}
      <EntityLink id={e.target} name={nameOf(e.target)} self={d.id} />
      {e.detail && <span className="text-muted-foreground"> ({e.detail})</span>}
      {date && <span className="text-muted-foreground">, {fmtDate(date)}</span>}
      <RefMark n={fact.ref} /> <VerdictMark detail={markForEdge(e)} className="ml-0.5" />
    </li>
  );
}

const SHOW = 12;

export function FactList({ facts, d }: { facts: WikiFact[]; d: EntityDetail }) {
  const head = facts.slice(0, SHOW);
  const rest = facts.slice(SHOW);
  return (
    <>
      <ul className="list-disc space-y-1.5 pl-5 text-sm marker:text-muted-foreground">
        {head.map((f) => (
          <FactSentence key={f.edge.id} fact={f} d={d} />
        ))}
      </ul>
      {rest.length > 0 && (
        <details className="mt-2 text-sm">
          <summary className="cursor-pointer text-primary hover:underline">Show {rest.length} more</summary>
          <ul className="mt-1.5 list-disc space-y-1.5 pl-5 marker:text-muted-foreground">
            {rest.map((f) => (
              <FactSentence key={f.edge.id} fact={f} d={d} />
            ))}
          </ul>
        </details>
      )}
    </>
  );
}

const TL_DOT: Record<string, string> = {
  fact: "bg-primary",
  alert: "bg-danger",
  outage: "bg-warning",
  position: "bg-success",
  statement: "bg-info",
};

export function Timeline({ items }: { items: Article["timeline"] }) {
  return (
    <ol className="relative space-y-3 border-l pl-4 text-sm">
      {items.map((t, i) => (
        <li key={i} className="relative">
          <span className={cn("absolute top-1.5 -left-[1.3rem] size-2.5 rounded-full ring-2 ring-card", TL_DOT[t.kind] ?? "bg-primary")} aria-hidden />
          <p className="text-xs text-muted-foreground">
            <time dateTime={t.date}>{fmtDate(t.date)}</time> · {t.kind}
            {t.publisher && <> · {t.publisher}</>}
          </p>
          <p className="leading-snug">
            {t.text}
            <RefMark n={t.ref} />
          </p>
        </li>
      ))}
    </ol>
  );
}

export function RelatedList({ related }: { related: Article["related"] }) {
  return (
    <div className="grid gap-4 sm:grid-cols-2">
      {related.map((g) => {
        const st = groupStyle(g.key);
        const Icon = st.icon;
        return (
          <div key={g.key}>
            <h3 className="mb-1 flex items-center gap-1.5 text-xs font-semibold tracking-wide text-muted-foreground uppercase">
              <Icon className="size-3.5" style={{ color: `var(--kind-${g.key})` }} aria-hidden /> {g.label} ({g.items.length})
            </h3>
            <ul className="flex flex-wrap gap-1.5">
              {g.items.map((n) => (
                <li key={n.id}>
                  <Link
                    href={`/wiki/${n.id}`}
                    className="inline-flex max-w-[16rem] items-center rounded-md border bg-surface px-2 py-0.5 text-sm hover:border-primary/50 hover:bg-accent"
                  >
                    <span className="truncate">{n.name}</span>
                  </Link>
                </li>
              ))}
            </ul>
          </div>
        );
      })}
    </div>
  );
}

export function References({ refs }: { refs: WikiRef[] }) {
  return (
    <ol className="space-y-3 text-sm">
      {refs.map((r) => {
        const href = safeHttpUrl(r.url);
        return (
          <li key={r.key} id={`ref-${r.n}`} className="flex scroll-mt-20 gap-2 rounded-md target:bg-brand-soft target:px-2 target:py-1">
            <span className="w-7 shrink-0 text-right text-muted-foreground tabular-nums">{r.n}.</span>
            <div className="min-w-0">
              <p>
                <span className="font-medium">{r.publisher}</span>
                {r.published_at && <span className="text-muted-foreground"> ({fmtDate(r.published_at)})</span>}
                {". "}
                {href ? (
                  <a href={href} target="_blank" rel="noopener noreferrer" className="break-words text-primary hover:underline">
                    {r.title ?? r.label} <LinkIcon className="inline size-3" aria-hidden />
                  </a>
                ) : (
                  <span>{r.title ?? r.label}</span>
                )}
              </p>
              {r.quotes.slice(0, 3).map((q) => (
                <blockquote key={q} className="mt-1 border-l-2 border-primary/40 pl-2 text-xs text-foreground/80 italic">
                  &ldquo;{q}&rdquo;
                </blockquote>
              ))}
              {r.quotes.length > 3 && <p className="mt-1 text-xs text-muted-foreground">+{r.quotes.length - 3} more quotes</p>}
            </div>
          </li>
        );
      })}
    </ol>
  );
}
