"use server";

import { AuthError } from "next-auth";
import { signIn } from "@/auth";

export type LoginState = { error?: string };

export async function loginAction(_prev: LoginState, form: FormData): Promise<LoginState> {
  const username = String(form.get("username") ?? "");
  const next = String(form.get("next") ?? "/workspace");
  try {
    await signIn("demo", { username, redirectTo: next.startsWith("/") && !next.startsWith("//") ? next : "/workspace" });
    return {};
  } catch (e) {
    if (e instanceof AuthError) {
      const code = (e as AuthError & { code?: string }).code;
      return {
        error:
          code === "api_unreachable"
            ? "The market-radar API is not reachable. Start it with `docker compose up -d api`."
            : "Unknown or inactive user.",
      };
    }
    throw e; // the redirect after a successful sign-in
  }
}
