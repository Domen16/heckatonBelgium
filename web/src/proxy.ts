// Every page needs a session except /login. Auth.js's `authorized` callback (src/auth.ts) decides,
// and redirects to /login when it says no.
export { auth as proxy } from "@/auth";

export const config = {
  matcher: ["/((?!api/auth|_next/static|_next/image|favicon.ico|.*\\.(?:svg|png|ico|webp)$).*)"],
};
