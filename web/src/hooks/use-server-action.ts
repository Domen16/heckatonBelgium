"use client";

import { useTransition } from "react";
import { toast } from "sonner";
import type { ActionResult } from "@/lib/api/result";

/**
 * Runs a server action in a transition and reports the outcome as a toast:
 * the API's own message on failure, `success(data)` (if given) on success.
 *
 *   const [pending, run] = useServerAction();
 *   run(() => markRead(id), { success: () => "Marked read" });
 */
export function useServerAction() {
  const [pending, start] = useTransition();
  function run<T>(
    action: () => Promise<ActionResult<T>>,
    opts: { success?: (data: T) => string | null; onSuccess?: (data: T) => void } = {},
  ) {
    start(async () => {
      let r: ActionResult<T>;
      try {
        r = await action();
      } catch {
        toast.error("The request failed. Check your connection and try again.");
        return;
      }
      if (!r.ok) {
        toast.error(r.message);
        return;
      }
      const msg = opts.success?.(r.data);
      if (msg) toast.success(msg);
      opts.onSuccess?.(r.data);
    });
  }
  return [pending, run] as const;
}
