/**
 * Authentication (Auth.js v5).
 *
 * Demo: the "demo" Credentials provider posts a username to the API's POST /login and keeps the
 * API token it returns INSIDE the encrypted, httpOnly Auth.js session cookie. The token is never
 * put on the session object, so neither browser JS nor /api/auth/session can read it; only
 * server code can, through getApiToken() in lib/api/server.ts.
 *
 * Production (Microsoft Entra ID): add the provider below and, in the jwt callback, store
 * `account.access_token` as `apiToken` (the API's current_user then validates Entra tokens).
 * Nothing else in the app changes: every API call already sends whatever `apiToken` holds.
 *
 *   import MicrosoftEntraID from "next-auth/providers/microsoft-entra-id"
 *   MicrosoftEntraID({
 *     clientId: process.env.AUTH_MICROSOFT_ENTRA_ID_ID,
 *     clientSecret: process.env.AUTH_MICROSOFT_ENTRA_ID_SECRET,
 *     issuer: process.env.AUTH_MICROSOFT_ENTRA_ID_ISSUER,
 *     authorization: { params: { scope: "openid profile email api://market-radar/.default" } },
 *   })
 */
import NextAuth, { CredentialsSignin } from "next-auth";
import Credentials from "next-auth/providers/credentials";
import type { LoginResult } from "@/lib/api/models";

const API_URL = process.env.API_URL ?? "http://localhost:8000";
const SESSION_HOURS = 12; // the API's demo tokens are valid for 12 h

class UnknownUser extends CredentialsSignin {
  code = "unknown_user";
}
class ApiDown extends CredentialsSignin {
  code = "api_unreachable";
}

declare module "next-auth" {
  interface User {
    username?: string;
    role?: string;
    apiToken?: string;
    apiTokenExpires?: number;
  }
  interface Session {
    user: { username: string; name: string; role: string };
  }
}

declare module "next-auth/jwt" {
  interface JWT {
    username?: string;
    role?: string;
    apiToken?: string;
    apiTokenExpires?: number;
  }
}

export const { handlers, auth, signIn, signOut } = NextAuth({
  session: { strategy: "jwt", maxAge: SESSION_HOURS * 3600 },
  pages: { signIn: "/login" },
  trustHost: true,
  providers: [
    Credentials({
      id: "demo",
      name: "Demo user",
      credentials: { username: { label: "Username" } },
      async authorize(credentials) {
        const username = String(credentials?.username ?? "").trim().toLowerCase();
        if (!username) throw new UnknownUser();
        let res: Response;
        try {
          res = await fetch(`${API_URL}/login`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ username }),
            cache: "no-store",
          });
        } catch {
          throw new ApiDown();
        }
        if (res.status === 401) throw new UnknownUser();
        if (!res.ok) throw new ApiDown();
        const data = (await res.json()) as LoginResult;
        return {
          id: data.user.username,
          name: data.user.display_name,
          username: data.user.username,
          role: data.user.role,
          apiToken: data.token,
          apiTokenExpires: data.expires_at,
        };
      },
    }),
  ],
  callbacks: {
    jwt({ token, user }) {
      if (user) {
        token.username = user.username;
        token.role = user.role;
        token.apiToken = user.apiToken;
        token.apiTokenExpires = user.apiTokenExpires;
      }
      return token;
    },
    // Only harmless fields reach the session. The API token stays in the encrypted cookie.
    session({ session, token }) {
      session.user = {
        ...session.user,
        username: token.username ?? "",
        name: session.user?.name ?? token.username ?? "",
        role: token.role ?? "",
      };
      return session;
    },
    authorized({ auth: session, request }) {
      const { pathname } = request.nextUrl;
      if (pathname === "/login") return true;
      const expires = (session as { expires?: string } | null)?.expires;
      return !!session?.user && (!expires || new Date(expires) > new Date());
    },
  },
});
