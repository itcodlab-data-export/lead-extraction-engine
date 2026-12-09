import { cn } from "@/lib/utils";

export function Stat({ label, value, hint, className }: { label: string; value: string | number; hint?: string; className?: string }) {
  return (
    <div className={cn("min-w-0", className)}>
      <div className="text-[12px] font-medium text-ink-3">{label}</div>
      <div className="num mt-1 truncate text-[28px] font-semibold tracking-[-0.02em] text-ink">{value}</div>
      {hint ? <div className="mt-0.5 text-[12px] text-ink-2">{hint}</div> : null}
    </div>
  );
}
