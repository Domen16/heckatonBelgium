"use client";

import { Switch } from "@/components/ui/switch";
import { useServerAction } from "@/hooks/use-server-action";
import { setWatchActive } from "./actions";

export function WatchToggle({ id, active, name }: { id: number; active: boolean; name: string }) {
  const [pending, run] = useServerAction();
  return (
    <label className="flex items-center gap-2 text-xs text-muted-foreground">
      <Switch
        checked={active}
        disabled={pending}
        aria-label={`${active ? "Turn off" : "Turn on"} ${name}`}
        onCheckedChange={(on) => run(() => setWatchActive(id, on), { success: () => (on ? `${name} is on` : `${name} is off (nothing deleted)`) })}
      />
      {active ? "On" : "Off"}
    </label>
  );
}
