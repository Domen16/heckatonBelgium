import { PageSkeleton } from "@/components/page-skeleton";

export default function Loading() {
  return <PageSkeleton label="Loading the knowledge graph" toolbar rows={1} rowClass="h-[28rem]" />;
}
