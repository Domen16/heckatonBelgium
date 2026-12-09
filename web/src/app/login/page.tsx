import type { Metadata } from "next";
import { Radar, KeyRound } from "lucide-react";
import type { DemoUser } from "@/lib/api/models";
import { LoginPicker } from "./login-picker";

export const metadata: Metadata = { title: "Sign in" };

const API_URL = process.env.API_URL ?? "http://localhost:8000";

async function demoUsers(): Promise<DemoUser[] | null> {
  try {
    const res = await fetch(`${API_URL}/users`, { cache: "no-store" });
    if (!res.ok) return null;
    // the setup script's account is not a person
    return ((await res.json()) as DemoUser[]).filter((u) => u.job_title !== "automation");
  } catch {
    return null;
  }
}

export default async function LoginPage({ searchParams }: PageProps<"/login">) {
  const sp = await searchParams;
  const next = typeof sp.callbackUrl === "string" ? new URL(sp.callbackUrl, "http://x").pathname : "/workspace";
  const users = await demoUsers();

  return (
    <main className="flex min-h-dvh flex-col bg-background">
      <div className="h-1.5 bg-appbar" />
      <div className="mx-auto flex w-full max-w-md flex-1 flex-col justify-center px-4 py-10">
        <div className="mb-6 flex items-center gap-3">
          <span className="flex size-10 items-center justify-center rounded-lg bg-appbar text-appbar-foreground">
            <Radar className="size-5" aria-hidden />
          </span>
          <div>
            <h1 className="font-heading text-xl font-semibold">Sign in to Market Radar</h1>
            <p className="text-sm text-muted-foreground">Approved-source market intelligence</p>
          </div>
        </div>

        <div className="rounded-lg border bg-card p-5 shadow-sm">
          {sp.expired && (
            <p className="mb-4 rounded-md bg-warning-soft px-3 py-2 text-sm text-warning">
              Your session expired. Please sign in again.
            </p>
          )}
          <button
            type="button"
            disabled
            className="mb-4 flex h-10 w-full items-center justify-center gap-2 rounded-md border text-sm text-muted-foreground"
            title="Single sign-on replaces the demo login in production"
          >
            <KeyRound className="size-4" aria-hidden /> Sign in with Microsoft (coming with Entra ID)
          </button>
          <div className="mb-3 flex items-center gap-3 text-xs text-muted-foreground">
            <span className="h-px flex-1 bg-border" /> Demo accounts <span className="h-px flex-1 bg-border" />
          </div>
          {users ? (
            <LoginPicker users={users} next={next} />
          ) : (
            <p role="alert" className="rounded-md bg-danger-soft px-3 py-2 text-sm text-danger">
              The market-radar API is not reachable. Start it with <code>docker compose up -d api</code>.
            </p>
          )}
        </div>
        <p className="mt-4 text-center text-xs text-muted-foreground">
          Demo login has no password. In production, users and roles come from Microsoft Entra ID groups.
        </p>
      </div>
    </main>
  );
}
