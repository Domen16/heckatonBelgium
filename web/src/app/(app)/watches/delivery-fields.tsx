"use client";

import { NumberField, RadioChoice } from "@/components/form/fields";
import type { Severity, Watch } from "@/lib/api/models";
import type { OverrideKey, WatchFormState } from "@/lib/domain/watch";

const THRESHOLDS: { key: OverrideKey; label: string; unit: string }[] = [
  { key: "price_above", label: "Price above", unit: "EUR/MWh" },
  { key: "price_below", label: "Price below", unit: "EUR/MWh" },
  { key: "imbalance_above", label: "Imbalance beyond", unit: "MW" },
];

const SEVERITY_OPTIONS = [
  ["info", "Info and up"],
  ["notable", "Notable and up"],
  ["major", "Major only"],
] as const satisfies readonly (readonly [Severity, string])[];

const CHANNEL_OPTIONS = [
  ["feed", "Feed"],
  ["email", "Email (demo: logged only)"],
  ["teams", "Teams (demo: logged only)"],
] as const satisfies readonly (readonly [Watch["channel"], string])[];

const TIMING_OPTIONS = [
  ["instant", "Right away"],
  ["daily", "Daily digest"],
  ["weekly", "Weekly digest"],
] as const satisfies readonly (readonly [Watch["timing"], string])[];

/** Personal thresholds on top of the shared rules. Empty = the rule's own threshold. */
export function ThresholdFields({
  value,
  onChange,
}: {
  value: WatchFormState["overrides"];
  onChange: (v: WatchFormState["overrides"]) => void;
}) {
  return (
    <div className="grid gap-3 sm:grid-cols-3">
      {THRESHOLDS.map((t) => (
        <NumberField
          key={t.key}
          id={t.key}
          label={t.label}
          unit={t.unit}
          value={value[t.key]}
          onChange={(v) => onChange({ ...value, [t.key]: v })}
          placeholder="rule default"
        />
      ))}
    </div>
  );
}

type Delivery = Pick<WatchFormState, "min_severity" | "channel" | "timing">;

/** "How to tell me": minimum severity, channel and timing. */
export function DeliveryFields({ value, onChange }: { value: Delivery; onChange: (patch: Partial<Delivery>) => void }) {
  return (
    <div className="grid gap-4 sm:grid-cols-3">
      <RadioChoice label="Minimum severity" value={value.min_severity} onChange={(min_severity) => onChange({ min_severity })} options={SEVERITY_OPTIONS} />
      <RadioChoice label="Channel" value={value.channel} onChange={(channel) => onChange({ channel })} options={CHANNEL_OPTIONS} />
      <RadioChoice label="Timing" value={value.timing} onChange={(timing) => onChange({ timing })} options={TIMING_OPTIONS} />
    </div>
  );
}
