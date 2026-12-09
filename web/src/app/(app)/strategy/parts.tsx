import Link from "next/link";
import { ToneBadge } from "@/components/tone-badge";
import { cn } from "@/lib/utils";
import { fixMojibake } from "@/lib/text";
import {
  CONF_TONE, HORIZON, KIND, LEVEL_TONE, PATTERN, STATUS, evidenceAnchor, splitCards, stripCards,
  type EvidenceStatus, type StrategyArea, type StrategyItem,
} from "@/lib/domain/strategy";

/** What a piece of the analysis is: verified fact, inferred by rules, assumption, or checked prediction. */
export function StatusLabel({ status, labels, className }: { status: EvidenceStatus; labels?: Record<string, string>; className?: string }) {
  const s = STATUS[status];
  return (
    <span title={labels?.[status]} className={className}>
      <ToneBadge tone={s.tone}>{s.label}</ToneBadge>
    </span>
  );
}

export function LevelBadges({ item }: { item: Pick<StrategyItem, "kind" | "severity" | "confidence" | "horizon"> }) {
  return (
    <>
      <ToneBadge tone={KIND[item.kind].tone} uppercase>{KIND[item.kind].label}</ToneBadge>
      <ToneBadge tone={LEVEL_TONE[item.severity]}>Severity {item.severity}</ToneBadge>
      <ToneBadge tone={CONF_TONE[item.confidence]}>Confidence {item.confidence}</ToneBadge>
      <ToneBadge tone="neutral">{HORIZON[item.horizon]}</ToneBadge>
    </>
  );
}

/** Risk / opportunity card for the dashboard: what happened (facts), why it matters (checked prediction), areas. */
export function StrategyCard({ item }: { item: StrategyItem }) {
  const bar = { risk: "bg-danger", opportunity: "bg-success", watch: "bg-info" }[item.kind];
  return (
    <li className="relative overflow-hidden rounded-lg border bg-card p-3.5 pl-4.5 shadow-xs">
      <span className={cn("absolute inset-y-0 left-0 w-1", bar)} aria-hidden />
      <div className="flex flex-wrap items-center gap-1.5">
        <LevelBadges item={item} />
        <span className="ml-auto text-xs text-muted-foreground">{PATTERN[item.pattern] ?? item.pattern} · {item.evidence_count} cards</span>
      </div>
      <p className="mt-2 text-sm leading-snug font-semibold">
        <Link href={`/strategy/${item.id}`} className="hover:text-primary hover:underline">{fixMojibake(item.title)}</Link>
      </p>
      <p className="mt-1 line-clamp-2 text-sm text-muted-foreground">{fixMojibake(item.summary)}</p>
      {item.why && (
        <p className="mt-2 text-sm leading-snug">
          <span className="mr-1.5 text-xs font-semibold text-muted-foreground uppercase">Why it may matter</span>
          {stripCards(item.why)}
        </p>
      )}
      <div className="mt-2 flex flex-wrap gap-1">
        {item.areas.map((a) => (
          <Link key={a.key} href={`/strategy?area=${a.key}`} className="rounded-full border px-2 py-0.5 text-xs hover:bg-accent" title={a.rules.join("\n")}>
            {a.name}
          </Link>
        ))}
      </div>
    </li>
  );
}

/** Business impact: one row per area, how many risks / opportunities / watch items touch it. */
export function ImpactMatrix({ areas, active }: { areas: StrategyArea[]; active?: string }) {
  const max = Math.max(1, ...areas.map((a) => a.items));
  return (
    <table className="w-full text-sm">
      <caption className="sr-only">Business areas and how many items touch each</caption>
      <thead>
        <tr className="text-xs text-muted-foreground">
          <th scope="col" className="py-1 text-left font-medium">Area</th>
          <th scope="col" className="py-1 pl-3 text-right font-medium">Risk</th>
          <th scope="col" className="py-1 pl-3 text-right font-medium">Opp.</th>
          <th scope="col" className="py-1 pl-3 text-right font-medium">Watch</th>
          <th scope="col" className="w-16 py-1 pl-3 text-left font-medium">Items</th>
        </tr>
      </thead>
      <tbody>
        {areas.map((a) => (
          <tr key={a.key} className={cn("border-t", a.key === active && "bg-accent")}>
            <th scope="row" className="py-1.5 pr-2 text-left font-normal">
              <Link href={a.key === active ? "/strategy" : `/strategy?area=${a.key}`} className="hover:underline" aria-current={a.key === active ? "true" : undefined}>
                {a.name}
              </Link>
            </th>
            <td className="py-1.5 pl-3 text-right tabular-nums">{a.risk || <span className="text-muted-foreground">–</span>}</td>
            <td className="py-1.5 pl-3 text-right tabular-nums">{a.opportunity || <span className="text-muted-foreground">–</span>}</td>
            <td className="py-1.5 pl-3 text-right tabular-nums">{a.watch || <span className="text-muted-foreground">–</span>}</td>
            <td className="py-1.5 pl-3">
              <span className="flex h-1.5 overflow-hidden rounded-full bg-muted" title={`${a.items} items, ${a.high} high severity`}>
                <span className="bg-danger" style={{ width: `${(a.risk / max) * 100}%` }} />
                <span className="bg-success" style={{ width: `${(a.opportunity / max) * 100}%` }} />
                <span className="bg-info" style={{ width: `${(a.watch / max) * 100}%` }} />
              </span>
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

/** Model text with its [card:id] markers turned into numbered links to the evidence list below. */
export function CitedText({ text, order, className }: { text: string | null | undefined; order: string[]; className?: string }) {
  return (
    <span className={className}>
      {splitCards(text, order).map((p, i) =>
        "text" in p ? (
          <span key={i}>{p.text}</span>
        ) : (
          <a key={i} href={`#${evidenceAnchor(p.card)}`} className="mx-0.5 align-super text-[0.65rem] font-semibold text-brand-strong hover:underline">
            [{p.n || "?"}]
          </a>
        ),
      )}
    </span>
  );
}
