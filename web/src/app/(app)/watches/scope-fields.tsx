"use client";

import { Checkbox } from "@/components/ui/checkbox";
import { Field } from "@/components/form/fields";
import { TagInput } from "@/components/tag-input";
import type { ChangeRule } from "@/lib/api/models";
import { ruleLabel } from "@/lib/domain/rules";
import { toggleIn } from "@/lib/list";
import type { WatchFormState } from "@/lib/domain/watch";

type Scope = Pick<WatchFormState, "rules" | "publishers" | "topics" | "products" | "regions">;

const CHECKED = "has-[[data-state=checked]]:border-primary/60 has-[[data-state=checked]]:bg-accent";

/** "What to watch": rules, publishers, topics, products, regions. Empty = everything. */
export function ScopeFields({
  value,
  onChange,
  rules,
  publishers,
}: {
  value: Scope;
  onChange: (patch: Partial<Scope>) => void;
  rules: ChangeRule[];
  publishers: string[];
}) {
  return (
    <div className="grid gap-4">
      <Field label="Change rules" hint="Which kinds of change can alert you. None ticked = every rule.">
        <div className="grid gap-1.5 sm:grid-cols-2">
          {rules
            .filter((r) => r.enabled)
            .map((r) => (
              <label key={r.name} className={`flex cursor-pointer gap-2.5 rounded-md border bg-surface p-2.5 text-sm ${CHECKED}`}>
                <Checkbox
                  checked={value.rules.includes(r.name)}
                  onCheckedChange={() => onChange({ rules: toggleIn(value.rules, r.name) })}
                  className="mt-0.5"
                />
                <span>
                  <span className="block font-medium">{ruleLabel(r.name)}</span>
                  <span className="block text-xs text-muted-foreground">{r.description}</span>
                </span>
              </label>
            ))}
        </div>
      </Field>
      <Field label="Publishers" hint="Only approved sources can be watched. None ticked = all of them.">
        <div className="flex flex-wrap gap-1.5">
          {publishers.map((p) => (
            <label key={p} className={`flex cursor-pointer items-center gap-2 rounded-full border bg-surface px-3 py-1.5 text-sm ${CHECKED}`}>
              <Checkbox checked={value.publishers.includes(p)} onCheckedChange={() => onChange({ publishers: toggleIn(value.publishers, p) })} />
              {p}
            </label>
          ))}
        </div>
      </Field>
      <Field label="Topics" hint="Words matched in document titles (other names and FR/NL names count too).">
        <TagInput
          id="topics"
          value={value.topics}
          onChange={(topics) => onChange({ topics })}
          placeholder="Type a topic and press Enter"
          suggestions={["aFRR", "mFRR", "FCR", "balancing", "tariff", "network code", "REMIT", "capacity"]}
        />
      </Field>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Products">
          <TagInput
            id="products"
            value={value.products}
            onChange={(products) => onChange({ products })}
            placeholder="e.g. aFRR"
            suggestions={["aFRR", "mFRR", "FCR", "imbalance", "day-ahead"]}
          />
        </Field>
        <Field label="Regions">
          <TagInput id="regions" value={value.regions} onChange={(regions) => onChange({ regions })} placeholder="e.g. BE" suggestions={["BE", "EU"]} />
        </Field>
      </div>
    </div>
  );
}
