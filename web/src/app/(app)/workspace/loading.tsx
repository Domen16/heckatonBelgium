import { PageSkeleton } from "@/components/page-skeleton";

export default function Loading() {
  return <PageSkeleton label="Loading your workspace" rows={4} rowClass="h-40" />;
}
