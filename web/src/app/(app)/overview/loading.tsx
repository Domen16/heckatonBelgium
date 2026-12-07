import { Skeleton } from "@/components/ui/skeleton";

export default function Loading() {
  return (
    <div data-full aria-busy="true" aria-label="Loading the market overview" className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_27rem]">
      <div className="space-y-4">
        <Skeleton className="h-12 w-72" />
        <div className="grid grid-cols-2 gap-3 xl:grid-cols-4">
          {[0, 1, 2, 3].map((i) => (
            <Skeleton key={i} className="h-28 rounded-xl" />
          ))}
        </div>
        <Skeleton className="h-[22rem] rounded-xl" />
        <Skeleton className="h-64 rounded-xl" />
      </div>
      <Skeleton className="hidden h-[40rem] rounded-xl lg:block" />
    </div>
  );
}
