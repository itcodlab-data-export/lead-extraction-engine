import { cn } from "@/lib/utils";

/** Thin static linear bar. The only "running" indicator allowed (no pulsing, no blinking). */
export function Progress({ value, className, tone = "blue", label }: { value: number; className?: string; tone?: "blue" | "green" | "amber"; label?: string }) {
  const v = Math.max(0, Math.min(100, Number.isFinite(value) ? value : 0));
  const color = tone === "green" ? "bg-success" : tone === "amber" ? "bg-warning" : "bg-primary";
  return (
    <div role="progressbar" aria-label={label} aria-valuenow={Math.round(v)} aria-valuemin={0} aria-valuemax={100} className={cn("h-1 w-full overflow-hidden rounded-full bg-hairline", className)}>
      <div className={cn("h-full rounded-full transition-[width] duration-500 ease-out", color)} style={{ width: `${v}%` }} />
    </div>
  );
}
