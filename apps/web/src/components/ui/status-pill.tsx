import { Badge } from "./badge";

const TONE: Record<string, "neutral" | "blue" | "green" | "amber" | "red"> = {
  CREATED: "neutral", VALIDATING: "blue", RESERVED: "blue", QUEUED: "neutral", RUNNING: "blue", PAUSE_REQUESTED: "amber",
  PAUSED: "amber", FINALIZING: "blue", SUCCEEDED: "green", PARTIAL_SUCCESS: "amber", FAILED: "red", STALE_WORKER: "amber",
  BLOCKED_SOURCE: "red", CANCELLED: "neutral", NEEDS_REVIEW: "amber",
};
const DOT = { neutral: "#6B7280", blue: "#0071E3", green: "#10B981", amber: "#F59E0B", red: "#EF4444" };

/** Calm static status pill for the 15 campaign states. Never animated. */
export function StatusPill({ state }: { state: string }) {
  const tone = TONE[state] ?? "neutral";
  const label = state.charAt(0) + state.slice(1).toLowerCase().replace(/_/g, " ");
  return (
    <Badge tone={tone} data-testid="status-pill">
      <span aria-hidden className="inline-block h-1.5 w-1.5 rounded-full" style={{ background: DOT[tone] }} />
      {label}
    </Badge>
  );
}
