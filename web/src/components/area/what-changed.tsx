import { History } from "lucide-react";
import { api, toResult, unwrap } from "@/lib/api/server";
import Link from "next/link";
import type { IntelCard, IntelCards, IntelCategory } from "@/lib/api/models";
import { PillTabs, hrefWith } from "@/components/pill-tabs";
import { ErrorPanel } from "@/components/error-panel";
import { Panel } from "@/components/panel";
import { IntelCardItem } from "./intel-card";

const RANK = { major: 0, notable: 1, info: 2 } as const;

type CardFilter = { topics: string[]; companies: (number | string)[]; products: string[] } | null;

/**
 * Loads the cards of the given categories. mine=true keeps only cards about the topics, companies and
 * products of the user's watches; `filter` says what that was (all empty: the API returned everything).
 */
export async function loadCards(categories: IntelCategory[], limit = 200, mine = false) {
  const rs = await Promise.all(
    categories.map((category) =>
      toResult(() => unwrap<IntelCards & { filter: CardFilter }>(api().GET("/intel/cards", { params: { query: { category, limit, mine } } }))),
    ),
  );
  const failed = rs.find((r) => !r.ok);
  const cards = rs.flatMap((r) => (r.ok ? r.data.cards : []));
  const first = rs.find((r) => r.ok);
  const filter = first && first.ok ? first.data.filter : null;
  return { cards, error: failed && !failed.ok ? failed.message : null, filter };
}

/** "Everything | My watches" for an area; the choice lives in the URL (?mine=1). */
export function MineToggle({ path, params, mine, filter }: { path: string; params: Record<string, string | undefined>; mine: boolean; filter: CardFilter }) {
  const empty = mine && (!filter || (!filter.topics.length && !filter.companies.length && !filter.products.length));
  const named = filter ? [...filter.topics, ...filter.products].slice(0, 6).join(", ") : "";
  return (
    <div className="mb-3">
      <PillTabs
        label="Whose items"
        tabs={[
          { href: hrefWith(path, params, { mine: undefined }), label: "Everything", active: !mine },
          { href: hrefWith(path, params, { mine: "1" }), label: "My watches", active: mine },
        ]}
      />
      {empty && (
        <p className="mt-2 text-xs text-muted-foreground">
          Your watches name no topic, company or product yet, so everything is shown.{" "}
          <Link href="/watches/new" className="text-primary hover:underline">
            Add a watch
          </Link>
        </p>
      )}
      {mine && !empty && named && <p className="mt-2 text-xs text-muted-foreground">Only items about: {named}{filter && filter.companies.length ? ` and ${filter.companies.length} compan${filter.companies.length === 1 ? "y" : "ies"}` : ""}.</p>}
    </div>
  );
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
  toolbar,
  columns = 2,
}: {
  /** 1 in a narrow side rail */
  columns?: 1 | 2;
  toolbar?: React.ReactNode;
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
  const grid = columns === 2 ? "grid gap-2.5 xl:grid-cols-2" : "grid gap-2.5";
  return (
    <Panel title={title} icon={History} hint={hint}>
      {toolbar}
      {!cards.length && <p className="text-sm text-muted-foreground">Nothing new from the approved sources yet.</p>}
      <ul className={grid}>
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
          <ul className={`mt-2.5 ${grid}`}>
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
