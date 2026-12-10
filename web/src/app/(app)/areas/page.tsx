import type { Metadata } from "next";
import { Suspense } from "react";
import { PageHeader } from "@/components/page-header";
import { AreaStrip, AreaStripSkeleton } from "@/components/area/area-strip";

export const metadata: Metadata = { title: "Areas" };

/** All five areas at once: the phone's "Areas" tab, and a map of the app on desktop. */
export default function AreasHub() {
  return (
    <div data-full>
      <PageHeader title="Areas" description="One screen per subject: the latest numbers, what changed, what is coming up, and everything behind it." />
      <Suspense fallback={<AreaStripSkeleton large />}>
        <AreaStrip large />
      </Suspense>
    </div>
  );
}
