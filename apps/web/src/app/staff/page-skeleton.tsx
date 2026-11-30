import { Skeleton } from "@/components/ui/page-header";

/** Placeholder shown instantly while a staff page streams its data. */
export function PageSkeleton() {
  return (
    <div aria-label="Loading">
      <div className="mb-6 h-8 w-56 animate-pulse rounded-lg bg-border/60" />
      <Skeleton rows={5} />
    </div>
  );
}
