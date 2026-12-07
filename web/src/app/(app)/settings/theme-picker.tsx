"use client";

import { useSyncExternalStore } from "react";
import { useTheme } from "next-themes";
import { Monitor, Moon, Sun } from "lucide-react";
import { cn } from "@/lib/utils";

const OPTIONS = [
  { value: "light", label: "Light", icon: Sun },
  { value: "dark", label: "Dark", icon: Moon },
  { value: "system", label: "Same as my device", icon: Monitor },
] as const;

const noop = () => () => {};

export function ThemePicker() {
  const { theme, setTheme } = useTheme();
  // the theme is only known in the browser; render neutral first to avoid a mismatch
  const mounted = useSyncExternalStore(noop, () => true, () => false);
  return (
    <div role="radiogroup" aria-label="Theme" className="flex flex-wrap gap-2">
      {OPTIONS.map((o) => {
        const on = mounted && (theme ?? "system") === o.value;
        const Icon = o.icon;
        return (
          <button
            key={o.value}
            type="button"
            role="radio"
            aria-checked={on}
            onClick={() => setTheme(o.value)}
            className={cn(
              "flex items-center gap-2 rounded-lg border px-3 py-2 text-sm transition-colors hover:bg-muted",
              on && "border-primary bg-brand-soft font-semibold text-brand-strong hover:bg-brand-soft",
            )}
          >
            <Icon className="size-4" aria-hidden /> {o.label}
          </button>
        );
      })}
    </div>
  );
}
