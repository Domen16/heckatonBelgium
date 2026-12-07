"use client";

import { useEffect, useId, useRef, useState, useTransition } from "react";
import { Loader2, Search, X } from "lucide-react";
import { Input } from "@/components/ui/input";
import { groupStyle } from "@/components/graph/kinds";
import type { EntitySummary } from "@/lib/api/models";
import { cn } from "@/lib/utils";
import { searchEntities } from "../actions";

export interface LocalHit {
  id: number;
  kind: string;
  name: string;
}

/**
 * One search box for the graph. As you type, matching bubbles light up in the picture (onQuery),
 * and the list shows them first ("In this graph"), then matches anywhere in the graph database
 * ("Everywhere", picking one re-centres the graph). Enter takes the first hit; Escape clears.
 */
export function EntitySearch({
  onPick,
  onQuery,
  local = [],
  onLocal,
  placeholder = "Search entities, alerts, companies, rules…",
  className,
  shortcut = false,
}: {
  /** a bubble from anywhere: usually re-centres the graph on it */
  onPick: (id: number) => void;
  /** every keystroke, for highlighting */
  onQuery?: (q: string) => void;
  /** matches inside the graph on screen */
  local?: LocalHit[];
  onLocal?: (id: number) => void;
  placeholder?: string;
  className?: string;
  /** Ctrl/⌘ K focuses the box */
  shortcut?: boolean;
}) {
  const [q, setQ] = useState("");
  const [results, setResults] = useState<EntitySummary[]>([]);
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const [pending, start] = useTransition();
  const seq = useRef(0);
  const input = useRef<HTMLInputElement>(null);
  const listId = useId();

  useEffect(() => {
    const id = ++seq.current;
    const t = setTimeout(() => {
      start(async () => {
        const r = await searchEntities(q);
        if (id === seq.current) setResults(r.ok ? r.data : []);
      });
    }, 220);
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

  const localIds = new Set(local.map((l) => l.id));
  const shownLocal = q.trim() ? local.slice(0, 6) : [];
  const remote = results.filter((r) => !localIds.has(r.id)).slice(0, 8);
  const rows: { id: number; kind: string; name: string; local: boolean; extra?: number }[] = [
    ...shownLocal.map((l) => ({ ...l, local: true })),
    ...remote.map((r) => ({ id: r.id, kind: r.kind, name: r.name, local: false, extra: r.lines })),
  ];

  function change(v: string) {
    setQ(v);
    setOpen(true);
    setActive(0);
    onQuery?.(v);
  }

  function choose(row: (typeof rows)[number]) {
    if (row.local && onLocal) onLocal(row.id);
    else {
      onPick(row.id);
      change("");
    }
    setOpen(false);
  }

  return (
    <div className={cn("relative", className)}>
      <Search className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden />
      <Input
        ref={input}
        value={q}
        onChange={(e) => change(e.target.value)}
        onFocus={() => setOpen(true)}
        onBlur={() => setTimeout(() => setOpen(false), 150)}
        onKeyDown={(e) => {
          if (e.key === "ArrowDown") {
            e.preventDefault();
            setActive((a) => Math.min(rows.length - 1, a + 1));
          } else if (e.key === "ArrowUp") {
            e.preventDefault();
            setActive((a) => Math.max(0, a - 1));
          } else if (e.key === "Enter" && rows[active]) {
            e.preventDefault();
            choose(rows[active]);
          } else if (e.key === "Escape") {
            change("");
            setOpen(false);
          }
        }}
        placeholder={placeholder}
        className="bg-surface pr-16 pl-8"
        role="combobox"
        aria-expanded={open && rows.length > 0}
        aria-controls={listId}
        aria-activedescendant={open && rows[active] ? `${listId}-${active}` : undefined}
        aria-label="Search the knowledge graph"
      />
      <span className="absolute top-1/2 right-2 flex -translate-y-1/2 items-center gap-1">
        {pending && <Loader2 className="size-4 animate-spin text-muted-foreground" aria-hidden />}
        {q ? (
          <button type="button" aria-label="Clear the search" onClick={() => change("")} className="rounded p-0.5 text-muted-foreground hover:bg-accent">
            <X className="size-3.5" />
          </button>
        ) : (
          shortcut && <kbd className="hidden rounded border bg-muted px-1.5 text-[10px] text-muted-foreground sm:inline">Ctrl K</kbd>
        )}
      </span>
      {open && rows.length > 0 && (
        <ul id={listId} role="listbox" className="absolute z-50 mt-1 max-h-80 w-full min-w-72 overflow-auto rounded-md border bg-popover p-1 shadow-md">
          {rows.map((r, i) => {
            const g = groupStyle(r.kind);
            const Icon = g.icon;
            const head = i === 0 ? (r.local ? "In this graph" : "Everywhere") : r.local !== rows[i - 1].local ? "Everywhere (re-centres the graph)" : null;
            return (
              <li key={`${r.local}-${r.id}`} role="presentation">
                {head && <p className="px-2 pt-1.5 pb-1 text-[11px] font-semibold tracking-wide text-muted-foreground uppercase">{head}</p>}
                <button
                  id={`${listId}-${i}`}
                  role="option"
                  aria-selected={i === active}
                  type="button"
                  onMouseDown={(e) => e.preventDefault()}
                  onMouseEnter={() => setActive(i)}
                  onClick={() => choose(r)}
                  className={cn("flex w-full items-center gap-2 rounded px-2 py-1.5 text-left text-sm", i === active && "bg-accent")}
                >
                  <Icon className="size-4 shrink-0" style={{ color: `var(--kind-${g.key})` }} aria-hidden />
                  <span className="min-w-0 flex-1 truncate">{r.name}</span>
                  <span className="shrink-0 text-[11px] text-muted-foreground">{g.singular.split(" ")[0]}</span>
                </button>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
