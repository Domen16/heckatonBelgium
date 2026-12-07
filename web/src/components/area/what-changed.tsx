import { History } from "lucide-react";
import { api, toResult, unwrap } from "@/lib/api/server";
import type { IntelCard, IntelCards, IntelCategory } from "@/lib/api/models";
import { ErrorPanel } from "@/components/error-panel";
import { Panel } from "@/components/panel";
import { IntelCardItem } from "./intel-card";

const RANK = { major: 0, notable: 1, info: 2 } as const;

/** Loads the cards of the given categories, newest and most severe first. */
export async function loadCards(categories: IntelCategory[], limit = 200) {
  const rs = await Promise.all(
    categories.map((category) => toResult(() => unwrap<IntelCards>(api().GET("/intel/cards", { params: { query: { category, limit } } })))),
  );
  const failed = rs.find((r) => !r.ok);
  const cards = rs.flatMap((r) => (r.ok ? r.data.cards : []));
  return { cards, error: failed && !failed.ok ? failed.message : null };
}

/**
 * "What changed": notable and major cards first; routine ones (e.g. a calm market day) only when nothing
 * more important happened, and folded away under "Show routine items".
 */
export function WhatChanged({
  cards,
  canAsk,
  hrefOf,
  title = "What changed",
  hint = "Verified items from approved sources, most important first.",
  max = 8,
}: {
  cards: IntelCard[];
  canAsk: boolean;
  hrefOf?: (c: IntelCard) => string | undefined;
  title?: string;
  hint?: string;
  max?: number;
}) {
  const byTime = (a: IntelCard, b: IntelCard) => (b.happened_at ?? "").localeCompare(a.happened_at ?? "");
  const important = cards.filter((c) => c.severity !== "info").sort((a, b) => RANK[a.severity] - RANK[b.severity] || byTime(a, b));
  const routine = cards.filter((c) => c.severity === "info").sort(byTime);
  const head = important.length ? important.slice(0, max) : routine.slice(0, Math.min(max, 4));
  const rest = important.length ? important.slice(max) : routine.slice(Math.min(max, 4));
  const tail = important.length ? routine : [];
  return (
    <Panel title={title} icon={History} hint={hint}>
      {!cards.length && <p className="text-sm text-muted-foreground">Nothing new from the approved sources yet.</p>}
      <ul className="space-y-2.5">
        {head.map((c) => (
          <IntelCardItem key={c.id} c={c} canAsk={canAsk} href={hrefOf?.(c)} />
        ))}
      </ul>
      {rest.length + tail.length > 0 && (
        <details className="mt-3">
          <summary className="cursor-pointer text-sm text-primary hover:underline">
            {rest.length ? `Show ${rest.length} more` : ""}
            {rest.length && tail.length ? " and " : ""}
            {tail.length ? `${tail.length} routine item${tail.length === 1 ? "" : "s"}` : ""}
          </summary>
          <ul className="mt-2.5 space-y-2.5">
            {[...rest, ...tail].slice(0, 60).map((c) => (
              <IntelCardItem key={c.id} c={c} canAsk={canAsk} href={hrefOf?.(c)} />
            ))}
          </ul>
        </details>
      )}
    </Panel>
  );
}

export function CardsError({ message }: { message: string | null }) {
  return message ? <ErrorPanel title="Some updates could not be loaded" message={message} /> : null;
}
