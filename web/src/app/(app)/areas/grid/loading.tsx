import { PageSkeleton } from "@/components/page-skeleton";

export default function Loading() {
  return <PageSkeleton label="Loading the area" toolbar rows={3} rowClass="h-40" />;
}
