import { PageSkeleton } from "@/components/page-skeleton";

export default function Loading() {
  return <PageSkeleton label="Loading the agent" rows={3} rowClass="h-48" />;
}
