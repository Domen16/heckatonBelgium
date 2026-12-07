import { signOut } from "@/auth";
import { api, getMe, toResult, unwrap } from "@/lib/api/server";
import type { Shell } from "@/lib/api/models";
import { navFor } from "@/lib/nav";
import { NavRail, BottomNav } from "@/components/shell/nav";
import { AsOf, Brand, CountryChip, FeedBell, Tickers } from "@/components/shell/top-bar";
import { GlobalSearch } from "@/components/shell/global-search";
import { SystemHealth } from "@/components/shell/system-health";
import { UserMenu } from "@/components/shell/user-menu";
import { ErrorPanel } from "@/components/error-panel";

async function signOutAction() {
  "use server";
  await signOut({ redirectTo: "/login" });
}

export default async function AppLayout({ children }: { children: React.ReactNode }) {
  // toResult lets redirect() through, so an expired token still goes to /login
  const [r, s] = await Promise.all([toResult(getMe), toResult(() => unwrap<Shell>(api().GET("/shell")))]);
  if (!r.ok) {
    return (
      <main className="mx-auto max-w-lg p-6">
        <ErrorPanel title="Market Radar is unavailable" message={r.message} />
      </main>
    );
  }
  const me = r.data;
  const nav = navFor(me.permissions);
  const allowed = nav.map((n) => n.href);
  // The frame still works if /shell fails: no tickers, no badges.
  const shell = s.ok ? s.data : null;
  const counts = { unread: shell?.unread, review: shell?.review.total };
  const health = shell && <SystemHealth health={shell.health} href={allowed.includes("/agents") ? "/agents" : undefined} />;

  return (
    <div className="flex min-h-dvh flex-col">
      <a
        href="#main"
        className="sr-only z-50 rounded bg-primary px-3 py-2 text-primary-foreground focus:not-sr-only focus:fixed focus:top-2 focus:left-2"
      >
        Skip to content
      </a>
      <header className="sticky top-0 z-40 flex h-16 shrink-0 items-center gap-4 border-b bg-appbar px-4 text-appbar-foreground lg:gap-6">
        <Brand />
        <span className="hidden h-8 w-px bg-border lg:block" aria-hidden />
        <GlobalSearch />
        <CountryChip />
        <span className="hidden h-8 w-px bg-border 2xl:block" aria-hidden />
        {shell && <Tickers tickers={shell.tickers} />}
        <div className="ml-auto flex items-center gap-3 lg:gap-5">
          {shell && <AsOf at={shell.tickers.as_of} />}
          <FeedBell unread={shell?.unread ?? 0} />
          <UserMenu me={me} signOutAction={signOutAction} />
        </div>
      </header>
      <div className="flex flex-1">
        <NavRail allowed={allowed} counts={counts} footer={health} />
        <main id="main" className="min-w-0 flex-1 px-4 pt-5 pb-24 sm:px-6 md:pb-10 lg:px-8">
          <div className="mx-auto max-w-4xl has-[[data-wide]]:max-w-7xl has-[[data-full]]:max-w-[110rem]">{children}</div>
        </main>
      </div>
      <BottomNav allowed={allowed} counts={counts} footer={health} />
    </div>
  );
}
