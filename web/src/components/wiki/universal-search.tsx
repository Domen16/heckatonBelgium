"use client";

import { useEffect, useId, useRef, useState, useTransition } from "react";
import { useRouter } from "next/navigation";
import { Loader2, Search, X } from "lucide-react";
import { Input } from "@/components/ui/input";
import type { SearchHit, SearchResult } from "@/lib/api/models";
import { hitHref, TYPE_LABEL } from "@/lib/wiki-links";
import { fmtDate } from "@/lib/format";
import { cn } from "@/lib/utils";
import { searchAll } from "@/app/(app)/wiki/actions";
import { Highlight } from "./highlight";
import { TypeIcon } from "./type-icon";

/**
 * One box for everything: entities, documents (full text), topics, market series, sources, alerts and
 * technology signals. Results come grouped by type with the matching words marked; Enter opens the
 * highlighted one, "See all results" opens the full results page. Ctrl/⌘ K focuses it.
 */
export function UniversalSearch({ className, shortcut = false }: { className?: string; shortcut?: boolean }) {
  const router = useRouter();
  const [q, setQ] = useState("");
  const [res, setRes] = useState<SearchResult | null>(null);
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const [pending, start] = useTransition();
  const seq = useRef(0);
  const input = useRef<HTMLInputElement>(null);
  const listId = useId();

  useEffect(() => {
    const id = ++seq.current;
    if (q.trim().length < 2) return; // nothing to search: no server call
    const t = setTimeout(() => {
      start(async () => {
        const r = await searchAll(q);
        if (id === seq.current) setRes(r.ok ? r.data : null);
      });
    }, 200);
    return () => clearTimeout(t);
  }, [q]);

  useEffect(() => {
    if (!shortcut) return;
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        input.current?.focus();
        input.current?.select();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [shortcut]);

  const hits: SearchHit[] = q.trim().length >= 2 && res ? res.groups.flatMap((g) => g.hits) : [];
  const allHref = `/wiki?q=${encodeURIComponent(q.trim())}`;
  const rows = hits.length + (hits.length ? 1 : 0); // + "see all"

  function go(href: string) {
    setOpen(false);
    setQ("");
    router.push(href);
  }

  return (
    <div className={cn("relative", className)}>
      <Search className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden />
      <Input
        ref={input}
        value={q}
        onChange={(e) => {
          setQ(e.target.value);
          setOpen(true);
          setActive(0);
        }}
        onFocus={() => setOpen(true)}
        onBlur={() => setTimeout(() => setOpen(false), 150)}
        onKeyDown={(e) => {
          if (e.key === "ArrowDown") {
            e.preventDefault();
            setActive((a) => Math.min(rows - 1, a + 1));
          } else if (e.key === "ArrowUp") {
            e.preventDefault();
            setActive((a) => Math.max(0, a - 1));
          } else if (e.key === "Enter" && q.trim().length >= 2) {
            e.preventDefault();
            go(active < hits.length ? hitHref(hits[active]) : allHref);
          } else if (e.key === "Escape") {
            setQ("");
            setOpen(false);
          }
        }}
        placeholder="Search everything: entities, documents, topics, markets…"
        className="bg-surface pr-16 pl-8"
        role="combobox"
        aria-expanded={open && rows > 0}
        aria-controls={listId}
        aria-activedescendant={open && rows ? `${listId}-${active}` : undefined}
        aria-label="Search all data"
      />
      <span className="absolute top-1/2 right-2 flex -translate-y-1/2 items-center gap-1">
        {pending && <Loader2 className="size-4 animate-spin text-muted-foreground" aria-hidden />}
        {q ? (
          <button type="button" aria-label="Clear the search" onClick={() => setQ("")} className="rounded p-0.5 text-muted-foreground hover:bg-accent">
            <X className="size-3.5" />
          </button>
        ) : (
          shortcut && <kbd className="hidden rounded border bg-muted px-1.5 text-[10px] text-muted-foreground sm:inline">Ctrl K</kbd>
        )}
      </span>
      {open && q.trim().length >= 2 && res && (
        <div id={listId} role="listbox" className="absolute z-50 mt-1 max-h-[70vh] w-full min-w-[28rem] overflow-auto rounded-md border bg-popover p-1 shadow-md">
          {!hits.length && <p className="px-2 py-3 text-sm text-muted-foreground">Nothing matches “{q.trim()}”.</p>}
          {res.groups.map((g) => (
            <div key={g.type} role="group" aria-label={TYPE_LABEL[g.type].many}>
              <p className="flex justify-between px-2 pt-2 pb-1 text-[11px] font-semibold tracking-wide text-muted-foreground uppercase">
                <span>{TYPE_LABEL[g.type].many}</span>
                <span className="font-normal tabular-nums">{g.total}</span>
              </p>
              {g.hits.map((h) => {
                const i = hits.indexOf(h);
                return (
                  <button
                    key={`${h.type}-${h.id}`}
                    id={`${listId}-${i}`}
                    role="option"
                    aria-selected={i === active}
                    type="button"
                    onMouseDown={(e) => e.preventDefault()}
                    onMouseEnter={() => setActive(i)}
                    onClick={() => go(hitHref(h))}
                    className={cn("flex w-full items-start gap-2 rounded px-2 py-1.5 text-left text-sm", i === active && "bg-accent")}
                  >
                    <TypeIcon type={h.type} kind={h.sub} className="mt-0.5 size-4 shrink-0 text-muted-foreground" />
                    <span className="min-w-0 flex-1">
                      <span className="block truncate font-medium">{h.title}</span>
                      {h.snippet && <Highlight text={h.snippet} className="line-clamp-1 text-xs text-muted-foreground" />}
                    </span>
                    {h.date && <span className="shrink-0 text-[11px] text-muted-foreground">{fmtDate(h.date)}</span>}
                  </button>
                );
              })}
            </div>
          ))}
          {hits.length > 0 && (
            <button
              id={`${listId}-${hits.length}`}
              role="option"
              aria-selected={active === hits.length}
              type="button"
              onMouseDown={(e) => e.preventDefault()}
              onMouseEnter={() => setActive(hits.length)}
              onClick={() => go(allHref)}
              className={cn("mt-1 w-full rounded border-t px-2 py-2 text-left text-sm font-medium text-primary", active === hits.length && "bg-accent")}
            >
              See all {res.total} results · {res.took_ms} ms
            </button>
          )}
        </div>
      )}
    </div>
  );
}
