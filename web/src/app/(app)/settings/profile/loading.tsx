import { PageSkeleton } from "@/components/page-skeleton";

export default function Loading() {
  return <PageSkeleton label="Loading your preferences" rows={3} rowClass="h-32" />;
}
