"use client";

import { useState } from "react";
import { ArrowDown, ArrowUp, Eye, EyeOff, Loader2, RotateCcw, Save } from "lucide-react";
import { Button } from "@/components/ui/button";
import { ToneBadge } from "@/components/tone-badge";
import { useServerAction } from "@/hooks/use-server-action";
import { saveLayout } from "@/app/(app)/workspace/actions";
import type { WorkspaceWidget } from "@/lib/api/persona-models";
import { layoutBody, moveWidget, setHidden } from "@/lib/domain/personas";
import { cn } from "@/lib/utils";

/** Reorder and hide my widgets. Saved as my own layout; Reset goes back to my persona's. */
export function LayoutEditor({ widgets, customised }: { widgets: WorkspaceWidget[]; customised: boolean }) {
  const [list, setList] = useState(widgets);
  const [pending, run] = useServerAction();
  const dirty = JSON.stringify(list) !== JSON.stringify(widgets);
  return (
    <div>
      <ol className="divide-y rounded-md border">
        {list.map((w, i) => (
          <li key={w.id} className={cn("flex items-center gap-2 px-3 py-1.5 text-sm", w.hidden && "text-muted-foreground")}>
            <span className="w-6 text-xs text-muted-foreground tabular-nums">{i + 1}</span>
            <span className={cn("min-w-0 flex-1 truncate", w.hidden && "line-through")}>{w.title}</span>
            <span className="hidden text-xs text-muted-foreground sm:inline">{w.type.replace("_", " ")}</span>
            <Button size="icon-xs" variant="ghost" aria-label={`Move ${w.title} up`} disabled={i === 0} onClick={() => setList((l) => moveWidget(l, i, -1))}>
              <ArrowUp aria-hidden />
            </Button>
            <Button size="icon-xs" variant="ghost" aria-label={`Move ${w.title} down`} disabled={i === list.length - 1} onClick={() => setList((l) => moveWidget(l, i, 1))}>
              <ArrowDown aria-hidden />
            </Button>
            <Button size="icon-xs" variant="ghost" aria-label={w.hidden ? `Show ${w.title}` : `Hide ${w.title}`} aria-pressed={w.hidden} onClick={() => setList((l) => setHidden(l, i, !w.hidden))}>
              {w.hidden ? <EyeOff aria-hidden /> : <Eye aria-hidden />}
            </Button>
          </li>
        ))}
      </ol>
      <div className="mt-3 flex flex-wrap items-center gap-2">
        {customised && <ToneBadge tone="info">Custom layout</ToneBadge>}
        <Button
          size="sm"
          variant="outline"
          className="ml-auto"
          disabled={pending || !customised}
          onClick={() => run(() => saveLayout(null), { success: () => "Back to your persona's layout", onSuccess: (ws) => setList(ws.widgets) })}
        >
          <RotateCcw aria-hidden /> Reset
        </Button>
        <Button size="sm" disabled={pending || !dirty} onClick={() => run(() => saveLayout(layoutBody(list)), { success: () => "Layout saved", onSuccess: (ws) => setList(ws.widgets) })}>
          {pending ? <Loader2 className="animate-spin" aria-hidden /> : <Save aria-hidden />} Save layout
        </Button>
      </div>
    </div>
  );
}
