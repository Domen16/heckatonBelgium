"use client";

import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { RadioGroup, RadioGroupItem } from "@/components/ui/radio-group";

/** A labelled group of inputs with an optional hint line. */
export function Field({ label, hint, children }: { label: string; hint?: string; children: React.ReactNode }) {
  return (
    <div>
      <p className="text-sm font-medium">{label}</p>
      <p className="mb-1.5 text-xs text-muted-foreground">{hint}</p>
      {children}
    </div>
  );
}

export function NumberField({
  id,
  label,
  unit,
  value,
  onChange,
  placeholder,
}: {
  id: string;
  label: string;
  unit?: string;
  value: string;
  onChange: (v: string) => void;
  placeholder?: string;
}) {
  return (
    <div className="grid gap-1.5">
      <Label htmlFor={id}>{label}</Label>
      <div className="flex items-center gap-2">
        <Input id={id} type="number" inputMode="decimal" step="any" value={value} onChange={(e) => onChange(e.target.value)} placeholder={placeholder} />
        {unit && <span className="text-xs whitespace-nowrap text-muted-foreground">{unit}</span>}
      </div>
    </div>
  );
}

/** One choice out of a few, shown as radio buttons. */
export function RadioChoice<V extends string>({
  label,
  value,
  onChange,
  options,
}: {
  label: string;
  value: V;
  onChange: (v: V) => void;
  options: readonly (readonly [V, string])[];
}) {
  return (
    <fieldset>
      <legend className="mb-1.5 text-sm font-medium">{label}</legend>
      <RadioGroup value={value} onValueChange={(v) => onChange(v as V)} className="gap-1.5">
        {options.map(([v, text]) => (
          <label key={v} className="flex cursor-pointer items-center gap-2 text-sm">
            <RadioGroupItem value={v} />
            {text}
          </label>
        ))}
      </RadioGroup>
    </fieldset>
  );
}
