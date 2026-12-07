import { PageSkeleton } from "@/components/page-skeleton";

export default function FeedLoading() {
  return <PageSkeleton label="Loading your feed" toolbar rowClass="h-32" />;
}
