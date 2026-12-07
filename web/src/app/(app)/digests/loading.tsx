import { PageSkeleton } from "@/components/page-skeleton";

export default function Loading() {
  return <PageSkeleton label="Loading digests" rows={5} rowClass="h-14" />;
}
