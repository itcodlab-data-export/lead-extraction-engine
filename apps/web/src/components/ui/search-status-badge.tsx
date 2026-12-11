import { Badge } from "@/components/ui/badge";
import type { Overview } from "@/lib/api";

/** Static, non-blocking notice when paid search is paused; runs continue on the free public feeds. No animation. */
export function SearchStatusBadge({ ov }: { ov: Overview | null | undefined }) {
  const s = ov?.search?.serper;
  if (s !== "QUOTA_EXHAUSTED" && s !== "NO_KEY") return null;
  return (
    <div className="mb-4">
      <Badge tone="amber" className="whitespace-normal" data-testid="search-status" title="Discovery keeps running on free public feeds">
        {s === "QUOTA_EXHAUSTED" ? "Paid search quota used up · free public feeds active" : "Paid search off · free public feeds active"}
      </Badge>
    </div>
  );
}
