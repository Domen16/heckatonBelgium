"use client";

import { useActionState, useState } from "react";
import { ChevronRight, Loader2 } from "lucide-react";
import type { DemoUser } from "@/lib/api/models";
import { loginAction, type LoginState } from "./actions";

const ROLE_HINT: Record<string, string> = {
  viewer: "read and ask",
  proposer: "can propose sources",
  approver: "can approve sources",
  admin: "everything",
};

export function LoginPicker({ users, next }: { users: DemoUser[]; next: string }) {
  const [state, action, pending] = useActionState<LoginState, FormData>(loginAction, {});
  const [chosen, setChosen] = useState<string | null>(null);
  return (
    <form action={action}>
      <input type="hidden" name="next" value={next} />
      <ul className="divide-y rounded-md border">
        {users.map((u) => (
          <li key={u.username}>
            <button
              type="submit"
              name="username"
              value={u.username}
              disabled={pending}
              onClick={() => setChosen(u.username)}
              className="flex w-full items-center gap-3 px-3 py-2.5 text-left transition-colors hover:bg-accent focus-visible:bg-accent focus-visible:outline-none disabled:opacity-60"
            >
              <span className="flex size-9 shrink-0 items-center justify-center rounded-full bg-primary/10 text-sm font-semibold text-primary">
                {u.display_name.slice(0, 1)}
              </span>
              <span className="min-w-0 flex-1">
                <span className="block text-sm font-medium">{u.display_name}</span>
                <span className="block truncate text-xs text-muted-foreground">
                  {u.job_title} · <span className="capitalize">{u.role}</span>
                  {ROLE_HINT[u.role] ? `, ${ROLE_HINT[u.role]}` : ""}
                </span>
              </span>
              {pending && chosen === u.username ? (
                <Loader2 className="size-4 animate-spin text-muted-foreground" aria-hidden />
              ) : (
                <ChevronRight className="size-4 text-muted-foreground" aria-hidden />
              )}
            </button>
          </li>
        ))}
      </ul>
      {state.error && (
        <p role="alert" className="mt-3 rounded-md bg-danger-soft px-3 py-2 text-sm text-danger">
          {state.error}
        </p>
      )}
    </form>
  );
}
