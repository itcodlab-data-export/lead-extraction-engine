"use client";
import { useState } from "react";
import { cn } from "@/lib/utils";

export interface CapsuleBar { label: string; value: number }

/** Vertical pill-shaped neutral tracks filled bottom-up with a Mint/Teal/Blue gradient capsule. Clean zero-height tracks when data is 0. */
export function CapsuleBarChart({ bars, className }: { bars: CapsuleBar[]; className?: string }) {
  const [hover, setHover] = useState<number | null>(null);
  const max = Math.max(1, ...bars.map((b) => b.value));
  return (
    <div className={cn("flex items-end justify-between gap-2.5", className)}>
      {bars.map((b, i) => {
        const pct = Math.max(0, Math.min(100, (b.value / max) * 100));
        return (
          <div key={b.label} className="flex min-w-0 flex-1 flex-col items-center gap-2">
            <div className="relative h-32 w-full max-w-[28px] overflow-hidden rounded-full bg-track"
              onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)}>
              {pct > 0 ? (
                <div className="absolute inset-x-0 bottom-0 rounded-full"
                  style={{ height: `${pct}%`, background: "linear-gradient(180deg, #0071E3 0%, #14B8A6 60%, #10B981 100%)" }} />
              ) : null}
              {hover === i ? (
                <div className="num glass-tile absolute -top-7 left-1/2 -translate-x-1/2 whitespace-nowrap px-2 py-0.5 text-[11px] font-medium text-ink">{b.value.toLocaleString("en-US")}</div>
              ) : null}
            </div>
            <div className="text-[11px] text-ink-3">{b.label}</div>
          </div>
        );
      })}
    </div>
  );
}
