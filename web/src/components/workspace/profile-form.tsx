"use client";

import { useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import { ArrowLeft, ArrowRight, Check, Loader2, Search } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { ToneBadge } from "@/components/tone-badge";
import { useServerAction } from "@/hooks/use-server-action";
import { saveProfile } from "@/app/(app)/workspace/actions";
import type { ProfileIn, ProfileOptions } from "@/lib/api/persona-models";
import { formFromPersona, switchPersona, toggle } from "@/lib/domain/personas";
import { cn } from "@/lib/utils";

type Persona = ProfileOptions["personas"][number];

/** Multiple choice as toggle chips (keyboard and screen-reader friendly: real buttons with aria-pressed). */
function Chips({ label, hint, options, value, onChange }: {
  label: string; hint?: string; options: { key: string; label: string }[]; value: string[]; onChange: (v: string[]) => void;
}) {
  return (
    <fieldset>
      <legend className="text-sm font-medium">{label}</legend>
      {hint && <p className="mb-1.5 text-xs text-muted-foreground">{hint}</p>}
      <div className="flex flex-wrap gap-1.5">
        {options.map((o) => {
          const on = value.includes(o.key);
          return (
            <button
              key={o.key}
              type="button"
              aria-pressed={on}
              onClick={() => onChange(toggle(value, o.key))}
              className={cn(
                "inline-flex h-8 items-center gap-1 rounded-full border px-3 text-sm transition-colors",
                on ? "border-primary bg-primary text-primary-foreground" : "bg-surface hover:bg-accent hover:text-accent-foreground",
              )}
            >
              {on && <Check className="size-3.5" aria-hidden />}
              {o.label}
            </button>
          );
        })}
      </div>
    </fieldset>
  );
}

function PersonaPicker({ personas, value, onChange }: { personas: Persona[]; value: string; onChange: (p: Persona) => void }) {
  const groups: [string, Persona[]][] = [
    ["Operational personas (National Control Centre)", personas.filter((p) => p.kind === "operational")],
    ["Functional personas (Market Intelligence)", personas.filter((p) => p.kind === "functional")],
  ];
  return (
    <div className="space-y-4" role="radiogroup" aria-label="Your role">
      {groups.map(([title, list]) => (
        <section key={title}>
          <h3 className="mb-2 text-xs font-semibold tracking-wide text-muted-foreground uppercase">{title}</h3>
          <div className="grid gap-2.5 md:grid-cols-2">
            {list.map((p) => {
              const on = p.key === value;
              return (
                <button
                  key={p.key}
                  type="button"
                  role="radio"
                  aria-checked={on}
                  onClick={() => onChange(p)}
                  className={cn(
                    "rounded-lg border bg-card p-3.5 text-left shadow-xs transition-colors",
                    on ? "border-primary ring-2 ring-primary/30" : "hover:border-primary/50 hover:bg-accent",
                  )}
                >
                  <span className="flex items-center gap-2">
                    <span className="inline-flex size-8 shrink-0 items-center justify-center rounded-md bg-brand-soft text-xs font-bold text-brand-strong">{p.short}</span>
                    <span className="min-w-0 flex-1">
                      <span className="block font-semibold">{p.name}</span>
                      <span className="block truncate text-xs text-muted-foreground">{p.department}</span>
                    </span>
                    {on && <Check className="size-4 text-primary" aria-hidden />}
                  </span>
                  <span className="mt-2 block text-sm text-muted-foreground">{p.summary}</span>
                </button>
              );
            })}
          </div>
        </section>
      ))}
    </div>
  );
}

function CompanyPicker({ options, value, onChange }: { options: ProfileOptions["companies"]; value: number[]; onChange: (v: number[]) => void }) {
  const [q, setQ] = useState("");
  const shown = useMemo(() => {
    const s = q.trim().toLowerCase();
    return options.filter((c) => !s || c.name.toLowerCase().includes(s));
  }, [options, q]);
  return (
    <fieldset>
      <legend className="text-sm font-medium">Followed companies and organisations</legend>
      <p className="mb-1.5 text-xs text-muted-foreground">Events that name them rank higher; stakeholder widgets show them first. {value.length} chosen.</p>
      <div className="relative mb-2 max-w-sm">
        <Search className="pointer-events-none absolute top-2 left-2.5 size-4 text-muted-foreground" aria-hidden />
        <Input aria-label="Filter companies" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Filter" className="pl-8" />
      </div>
      <div className="grid max-h-64 gap-1 overflow-y-auto rounded-md border p-2 sm:grid-cols-2 lg:grid-cols-3">
        {shown.map((c) => {
          const id = `co-${c.id}`;
          return (
            <div key={c.id} className="flex items-center gap-2 rounded px-1.5 py-1 hover:bg-accent">
              <Checkbox id={id} checked={value.includes(c.id)} onCheckedChange={() => onChange(toggle(value, c.id))} />
              <Label htmlFor={id} className="min-w-0 flex-1 truncate font-normal">{c.name}</Label>
              <span className="text-[0.7rem] text-muted-foreground">{c.kind}</span>
            </div>
          );
        })}
      </div>
    </fieldset>
  );
}

const STEPS = ["Role", "Markets", "Interests", "Briefings"] as const;

/**
 * Onboarding (a short wizard) and Settings (everything on one page) share this form. Every choice can be changed later.
 * The persona changes what is shown and how it is ranked, never a permission.
 */
export function ProfileForm({ options, initial, mode }: { options: ProfileOptions; initial: ProfileIn | null; mode: "onboarding" | "settings" }) {
  const router = useRouter();
  const [form, setForm] = useState<ProfileIn>(initial ?? formFromPersona(options.personas[0]));
  const [step, setStep] = useState(0);
  const [pending, run] = useServerAction();
  const persona = options.personas.find((p) => p.key === form.persona);
  const set = <K extends keyof ProfileIn>(k: K, v: ProfileIn[K]) => setForm((f) => ({ ...f, [k]: v }));
  const techOptions = options.technologies.map((t) => ({ key: t.key, label: t.name }));
  const topicOptions = options.topics.map((t) => ({ key: t.key, label: t.parent ? `${t.name}` : t.name }));

  const submit = () =>
    run(() => saveProfile(form), {
      onSuccess: (r) => {
        const extra = r.alerts?.watch ? ` Your alerts watch "${r.alerts.name}" is on.` : "";
        toast.success((r.created ? "Welcome! Your workspace is ready." : "Preferences saved.") + extra + (r.layout_reset ? " New persona: layout reset." : ""));
        router.push("/workspace");
      },
    });

  const sections = [
    <PersonaPicker
      key="role"
      personas={options.personas}
      value={form.persona}
      onChange={(p) => setForm((f) => switchPersona(f, options.personas.find((x) => x.key === f.persona), p))}
    />,
    <div key="markets" className="space-y-5">
      <Chips label="Markets" hint="Pre-filled from your role; pick as many as you like." options={options.markets} value={form.markets} onChange={(v) => set("markets", v)} />
      <Chips label="Countries" options={options.countries} value={form.countries} onChange={(v) => set("countries", v)} />
      <Chips label="Products" options={options.products} value={form.products} onChange={(v) => set("products", v)} />
    </div>,
    <div key="interests" className="space-y-5">
      <Chips label="Topics" hint="Regulatory and market topics you follow." options={topicOptions} value={form.topics} onChange={(v) => set("topics", v)} />
      <Chips label="Technologies" options={techOptions} value={form.technologies} onChange={(v) => set("technologies", v)} />
      <CompanyPicker options={options.companies} value={form.companies} onChange={(v) => set("companies", v)} />
    </div>,
    <div key="briefings" className="space-y-5">
      <fieldset>
        <legend className="text-sm font-medium">Preferred briefing frequency</legend>
        <p className="mb-1.5 text-xs text-muted-foreground">Shift briefings suit control-room roles; you can always generate any briefing on demand.</p>
        <div className="flex flex-wrap gap-1.5" role="radiogroup" aria-label="Briefing frequency">
          {options.frequencies.map((f) => (
            <button
              key={f.key}
              type="button"
              role="radio"
              aria-checked={form.briefing_frequency === f.key}
              onClick={() => set("briefing_frequency", f.key)}
              className={cn(
                "inline-flex h-8 items-center rounded-full border px-3 text-sm",
                form.briefing_frequency === f.key ? "border-primary bg-primary text-primary-foreground" : "bg-surface hover:bg-accent",
              )}
            >
              {f.label}
            </button>
          ))}
        </div>
      </fieldset>
      <div className="flex items-start gap-2">
        <Checkbox id="alerts" checked={!!form.create_alerts} onCheckedChange={(v) => set("create_alerts", v === true)} />
        <div>
          <Label htmlFor="alerts">{mode === "onboarding" ? "Create my role's default alerts" : "Also add my role's default alerts (once)"}</Label>
          <p className="text-xs text-muted-foreground">One watch with the alert rules of {persona?.name ?? "your role"}, delivered to your feed. Change or switch it off under Watches.</p>
        </div>
      </div>
      <p className="rounded-md border bg-surface px-3 py-2 text-xs text-muted-foreground">
        Your persona personalises what you see and how it is ranked. It never changes your permissions: those come from your access role, set by an
        administrator.
      </p>
    </div>,
  ];

  if (mode === "settings") {
    return (
      <form
        className="space-y-6"
        onSubmit={(e) => {
          e.preventDefault();
          submit();
        }}
      >
        {sections.map((s, i) => (
          <section key={i} className="rounded-lg border bg-card p-4 shadow-xs">
            <h2 className="mb-3 text-sm font-semibold">{STEPS[i]}</h2>
            {s}
          </section>
        ))}
        <div className="sticky bottom-0 flex justify-end gap-2 border-t bg-background/95 py-3 backdrop-blur">
          <Button type="submit" disabled={pending}>
            {pending ? <Loader2 className="animate-spin" aria-hidden /> : <Check aria-hidden />} Save preferences
          </Button>
        </div>
      </form>
    );
  }

  const last = step === STEPS.length - 1;
  return (
    <div className="space-y-4">
      <ol className="flex flex-wrap items-center gap-2 text-sm" aria-label="Onboarding steps">
        {STEPS.map((s, i) => (
          <li key={s} className="flex items-center gap-2">
            <span
              aria-current={i === step ? "step" : undefined}
              className={cn(
                "inline-flex size-6 items-center justify-center rounded-full border text-xs font-semibold",
                i < step ? "border-primary bg-primary text-primary-foreground" : i === step ? "border-primary text-primary" : "text-muted-foreground",
              )}
            >
              {i < step ? <Check className="size-3.5" aria-hidden /> : i + 1}
            </span>
            <span className={i === step ? "font-medium" : "text-muted-foreground"}>{s}</span>
            {i < STEPS.length - 1 && <span className="mx-1 h-px w-6 bg-border" aria-hidden />}
          </li>
        ))}
        {persona && <ToneBadge tone="info" className="ml-auto">{persona.name}</ToneBadge>}
      </ol>
      <section className="rounded-lg border bg-card p-4 shadow-xs">{sections[step]}</section>
      <div className="flex justify-between gap-2">
        <Button type="button" variant="outline" disabled={step === 0 || pending} onClick={() => setStep((s) => s - 1)}>
          <ArrowLeft aria-hidden /> Back
        </Button>
        {last ? (
          <Button type="button" disabled={pending} onClick={submit}>
            {pending ? <Loader2 className="animate-spin" aria-hidden /> : <Check aria-hidden />} Open my workspace
          </Button>
        ) : (
          <Button type="button" onClick={() => setStep((s) => s + 1)}>
            Next <ArrowRight aria-hidden />
          </Button>
        )}
      </div>
    </div>
  );
}
