import { PageSkeleton } from "@/components/page-skeleton";

export default function Loading() {
  return <PageSkeleton label="Loading agent operations" toolbar rows={4} rowClass="h-40" />;
}
