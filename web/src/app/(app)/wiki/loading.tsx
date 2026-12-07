import { PageSkeleton } from "@/components/page-skeleton";

export default function Loading() {
  return <PageSkeleton label="Loading the wiki" toolbar rows={4} rowClass="h-20" />;
}
