import { cn } from "@/lib/utils";

/** Static placeholder block (deliberately no pulse animation). */
export function Skeleton({ className }: { className?: string }) {
  return <div aria-hidden className={cn("rounded-[8px] bg-[#1D1D1F]/[0.05]", className)} />;
}
