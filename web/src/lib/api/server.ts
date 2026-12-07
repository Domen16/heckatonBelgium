/**
 * The ONLY way this app talks to the market-radar API. Server-side only: the bearer token is
 * read from the encrypted Auth.js cookie here and never reaches the browser.
 */
import "server-only";
import { cache } from "react";
import { cookies, headers } from "next/headers";
import { redirect } from "next/navigation";
import createClient, { type Middleware } from "openapi-fetch";
import { getToken } from "next-auth/jwt";
import type { paths } from "./schema";
import type { Me } from "./models";
import type { ActionResult } from "./result";

const API_URL = process.env.API_URL ?? "http://localhost:8000";

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
    this.name = "ApiError";
  }
}

/** The API token from the session cookie, or null when not logged in. */
export const getApiToken = cache(async (): Promise<string | null> => {
  const jar = await cookies();
  const secureCookie = jar.has("__Secure-authjs.session-token");
  const jwt = await getToken({
    req: { headers: Object.fromEntries((await headers()).entries()) },
    secret: process.env.AUTH_SECRET,
    secureCookie,
    salt: secureCookie ? "__Secure-authjs.session-token" : "authjs.session-token",
  });
  if (!jwt?.apiToken) return null;
  if (jwt.apiTokenExpires && jwt.apiTokenExpires * 1000 < Date.now()) return null;
  return jwt.apiToken;
});

const authMiddleware: Middleware = {
  async onRequest({ request }) {
    const token = await getApiToken();
    if (token) request.headers.set("Authorization", `Bearer ${token}`);
    return request;
  },
};

function makeClient() {
  const client = createClient<paths>({ baseUrl: API_URL, cache: "no-store" });
  client.use(authMiddleware);
  return client;
}

/** Typed client (paths and request bodies come from /openapi.json). */
export const api = cache(makeClient);

function detailOf(error: unknown, fallback: string): string {
  if (error && typeof error === "object" && "detail" in error) {
    const d = (error as { detail: unknown }).detail;
    if (typeof d === "string") return d;
    if (Array.isArray(d)) return d.map((x) => (x as { msg?: string }).msg ?? String(x)).join("; ");
  }
  return fallback;
}

/**
 * Unwraps an openapi-fetch result. Throws ApiError with the API's own `detail` text (403 messages
 * come straight from the database rules and are meant to be shown). A 401 sends the user to /login.
 */
export async function unwrap<T>(
  call: Promise<{ data?: unknown; error?: unknown; response: Response }>,
): Promise<T> {
  let r: Awaited<typeof call>;
  try {
    r = await call;
  } catch (e) {
    // fetch() rejects with a TypeError when the API is down. Anything else (e.g. Next's own
    // dynamic-rendering signals from cookies()/headers()) must propagate untouched.
    if (e instanceof TypeError) {
      throw new ApiError(503, "The market-radar API is not reachable. Is `docker compose up -d api` running?");
    }
    throw e;
  }
  if (r.response.status === 401) redirect("/login?expired=1");
  if (!r.response.ok) {
    throw new ApiError(r.response.status, detailOf(r.error, `${r.response.status} ${r.response.statusText}`));
  }
  return r.data as T;
}

/** GET /me, once per request. Drives role-based navigation and buttons. */
export const getMe = cache(async (): Promise<Me> => unwrap<Me>(api().GET("/me")));

export function can(me: Me, permission: string): boolean {
  return me.permissions.includes(permission);
}

export type { ActionResult } from "./result";

/**
 * Runs API calls and returns an ActionResult instead of throwing. Used by server actions (never throw
 * raw errors at the client) and by pages (render an ErrorPanel instead of the error boundary).
 */
export async function toResult<T>(fn: () => Promise<T>): Promise<ActionResult<T>> {
  try {
    return { ok: true, data: await fn() };
  } catch (e) {
    if (e instanceof ApiError) return { ok: false, status: e.status, message: e.message };
    throw e; // redirect() and other framework signals must propagate
  }
}
