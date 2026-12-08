"use client";

import { useState } from "react";
import { Filter, RotateCcw } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import type { KgTypes, RelationStatus } from "@/lib/api/kg-models";
import { DEFAULT_STATUS, STATUS_INFO, activeFilterCount, relationLabel, type ExploreFilters } from "@/lib/domain/kg";

const FAMILY_LABEL: Record<string, string> = {
  actor: "Organisations",
  place: "Places",
  market: "Markets",
  thing: "Commodities, technologies, projects",
  rule: "Rules",
  information: "Documents",
  signal: "Events and signals",
};
const CONFIDENCE = [
  { v: 0, label: "Any" },
  { v: 0.5, label: "Unverified or better" },
  { v: 0.9, label: "Verified or better" },
  { v: 1, label: "Confirmed only" },
];

/** The Explore filters. Nothing changes until Apply, so a slow subgraph is loaded once, not on every click. */
export function KgFilters({
  value,
  types,
  pending,
  onApply,
}: {
  value: ExploreFilters;
  types: KgTypes;
  pending: boolean;
  onApply: (f: ExploreFilters) => void;
}) {
  const [f, setF] = useState(value);
  const toggle = <K extends "types" | "relations" | "countries" | "status">(k: K, v: ExploreFilters[K][number]) =>
    setF((x) => {
      const cur = x[k] as string[];
      return { ...x, [k]: cur.includes(v) ? cur.filter((y) => y !== v) : [...cur, v] };
    });
  const families = types.families
    .map((fam) => ({ fam, items: types.types.filter((t) => t.family === fam && t.count > 0) }))
    .filter((g) => g.items.length);
  const n = activeFilterCount(value);

  return (
    <form
      className="space-y-4 text-sm"
      onSubmit={(e) => {
        e.preventDefault();
        onApply(f);
      }}
    >
      <h2 className="flex items-center gap-1.5 font-semibold">
        <Filter className="size-4 text-primary" aria-hidden /> Filters
        {n > 0 && <span className="rounded-full bg-primary px-1.5 text-xs text-primary-foreground tabular-nums">{n}</span>}
      </h2>

      <Group legend="Entity types" hint="None ticked = all types. The centre always stays.">
        {families.map(({ fam, items }) => (
          <div key={fam} className="mb-2">
            <p className="mb-1 text-xs font-medium text-muted-foreground">{FAMILY_LABEL[fam] ?? fam}</p>
            {items.map((t) => (
              <Check key={t.key} checked={f.types.includes(t.key)} onChange={() => toggle("types", t.key)} label={t.label} count={t.count} title={t.description} />
            ))}
          </div>
        ))}
      </Group>

      <Group legend="Relation types" hint="None ticked = all relations.">
        {types.relation_types.map((r) => (
          <Check
            key={r.key}
            checked={f.relations.includes(r.key)}
            onChange={() => toggle("relations", r.key)}
            label={relationLabel(r.key)}
            count={r.count}
            title={r.count ? r.description : `${r.description}. No verified line of this type yet: new documents add them.`}
            disabled={!r.count}
          />
        ))}
      </Group>

      <Group legend="Countries" hint="Keep entities located in these countries.">
        <div className="flex flex-wrap gap-1.5">
          {types.countries.map((c) => (
            <button
              key={c.country}
              type="button"
              aria-pressed={f.countries.includes(c.country)}
              onClick={() => toggle("countries", c.country)}
              className="rounded-full border px-2 py-0.5 text-xs aria-pressed:border-primary aria-pressed:bg-primary aria-pressed:text-primary-foreground"
            >
              {c.country} <span className="opacity-70 tabular-nums">{c.n}</span>
            </button>
          ))}
        </div>
      </Group>

      <Group legend="Time range" hint="When it happened or was published.">
        <div className="grid grid-cols-2 gap-2">
          <label className="text-xs">
            From
            <Input type="date" value={f.since ?? ""} onChange={(e) => setF({ ...f, since: e.target.value || null })} />
          </label>
          <label className="text-xs">
            To
            <Input type="date" value={f.until ?? ""} onChange={(e) => setF({ ...f, until: e.target.value || null })} />
          </label>
        </div>
      </Group>

      <Group legend="Verification">
        {(["confirmed", "verified", "inferred"] as RelationStatus[]).map((s) => (
          <Check key={s} checked={f.status.includes(s)} onChange={() => toggle("status", s)} label={STATUS_INFO[s].label} title={STATUS_INFO[s].help} hint={STATUS_INFO[s].help} />
        ))}
        <label className="mt-2 block text-xs">
          Minimum confidence
          <select
            className="mt-1 block w-full rounded-md border bg-background px-2 py-1.5 text-sm"
            value={f.minConfidence}
            onChange={(e) => setF({ ...f, minConfidence: Number(e.target.value) })}
          >
            {CONFIDENCE.map((c) => (
              <option key={c.v} value={c.v}>
                {c.label}
              </option>
            ))}
          </select>
        </label>
        <Check checked={f.documents} onChange={() => setF({ ...f, documents: !f.documents })} label="Show documents as nodes" hint="Off: documents fold into the evidence of the links." />
      </Group>

      <div className="flex gap-2">
        <Button type="submit" size="sm" disabled={pending || !f.status.length}>
          {pending ? "Loading…" : "Apply"}
        </Button>
        <Button
          type="button"
          size="sm"
          variant="outline"
          onClick={() => {
            const reset = { ...value, types: [], relations: [], countries: [], since: null, until: null, status: DEFAULT_STATUS, minConfidence: 0, documents: false };
            setF(reset);
            onApply(reset);
          }}
        >
          <RotateCcw aria-hidden /> Reset
        </Button>
      </div>
      {!f.status.length && <p className="text-xs text-danger">Tick at least one verification status.</p>}
    </form>
  );
}

function Group({ legend, hint, children }: { legend: string; hint?: string; children: React.ReactNode }) {
  return (
    <fieldset className="border-t pt-3">
      <legend className="mb-1 text-xs font-semibold tracking-wide text-muted-foreground uppercase">{legend}</legend>
      {hint && <p className="mb-1.5 text-xs text-muted-foreground">{hint}</p>}
      {children}
    </fieldset>
  );
}

function Check({
  checked,
  onChange,
  label,
  count,
  title,
  hint,
  disabled,
}: {
  checked: boolean;
  onChange: () => void;
  label: string;
  count?: number;
  title?: string;
  hint?: string;
  disabled?: boolean;
}) {
  return (
    <label className={"flex items-start gap-2 py-0.5" + (disabled ? " opacity-50" : "")} title={title}>
      <input type="checkbox" className="mt-0.5 accent-[var(--primary)]" checked={checked} onChange={onChange} disabled={disabled} />
      <span className="min-w-0 flex-1">
        {label}
        {hint && <span className="block text-xs text-muted-foreground">{hint}</span>}
      </span>
      {count != null && <span className="text-xs text-muted-foreground tabular-nums">{count}</span>}
    </label>
  );
}
