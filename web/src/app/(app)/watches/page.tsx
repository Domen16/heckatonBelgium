import type { Metadata } from "next";
import Link from "next/link";
import { Eye, Plus } from "lucide-react";
import { api, toResult, unwrap } from "@/lib/api/server";
import type { Watch } from "@/lib/api/models";
import { Button } from "@/components/ui/button";
import { PageHeader } from "@/components/page-header";
import { EmptyState } from "@/components/empty-state";
import { ErrorPanel } from "@/components/error-panel";
import { WatchCard } from "./watch-card";

export const metadata: Metadata = { title: "Watches" };

export default async function WatchesPage() {
  const r = await toResult(() => unwrap<Watch[]>(api().GET("/watches")));
  if (!r.ok) return <ErrorPanel title="Could not load your watches" message={r.message} />;
  const watches = r.data;

  return (
    <div data-full>
      <PageHeader
        title="Watches"
        description="Your personal filters on the shared change detector. Changes are found once for everyone; each watch picks what matters to you."
        actions={
          <Button asChild>
            <Link href="/watches/new">
              <Plus aria-hidden /> New watch
            </Link>
          </Button>
        }
      />
      {watches.length === 0 ? (
        <EmptyState icon={Eye} title="No watches yet">
          Start from a template for your role (aFRR product owner, BSP account manager, market analyst).{" "}
          <Link href="/watches/new" className="text-primary underline">
            Create your first watch
          </Link>
          .
        </EmptyState>
      ) : (
        <ul className="grid gap-3 md:grid-cols-2">
          {watches.map((w) => (
            <li key={w.id}>
              <WatchCard w={w} />
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
