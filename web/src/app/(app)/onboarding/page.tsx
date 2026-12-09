import type { Metadata } from "next";
import Link from "next/link";
import { redirect } from "next/navigation";
import { api, toResult, unwrap } from "@/lib/api/server";
import type { MyProfile, ProfileOptions } from "@/lib/api/persona-models";
import { PageHeader } from "@/components/page-header";
import { ErrorPanel } from "@/components/error-panel";
import { ProfileForm } from "@/components/workspace/profile-form";

export const metadata: Metadata = { title: "Welcome" };

/** First visit: choose a role, markets, countries, products, interests and briefing rhythm. All can be changed later. */
export default async function OnboardingPage({ searchParams }: { searchParams: Promise<Record<string, string | string[] | undefined>> }) {
  const again = (await searchParams).again === "1";
  const [mine, opts] = await Promise.all([
    toResult(() => unwrap<MyProfile>(api().GET("/me/profile"))),
    toResult(() => unwrap<ProfileOptions>(api().GET("/profile/options"))),
  ]);
  if (mine.ok && !mine.data.needs_onboarding && !again) redirect("/workspace");
  if (!opts.ok) return <ErrorPanel title="Could not load the onboarding choices" message={opts.message} />;
  return (
    <div className="mx-auto max-w-4xl">
      <PageHeader
        title="Set up your workspace"
        description="Four short steps. Your choices decide which widgets you see and how intelligence is ranked for you; you can change everything later in Settings."
        actions={
          <Link href="/overview" className="text-sm text-muted-foreground hover:text-primary hover:underline">
            Skip for now
          </Link>
        }
      />
      <ProfileForm options={opts.data} initial={null} mode="onboarding" />
    </div>
  );
}
