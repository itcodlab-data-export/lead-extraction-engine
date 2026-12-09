import { Fragment } from "react";
import { cn } from "@/lib/utils";

/** 7-row activity grid of clean rounded micro-squares, 5-step opacity scale, native-tooltip values. Never animated. */
export function MicroTileHeatmap({ rows, cols, className }: { rows: { label: string; values: number[] }[]; cols: string[]; className?: string }) {
  const max = Math.max(1, ...rows.flatMap((r) => r.values));
  const step = (v: number) => { const f = v / max; return f <= 0 ? 0 : f < 0.2 ? 1 : f < 0.4 ? 2 : f < 0.65 ? 3 : f < 0.9 ? 4 : 5; };
  const bg = ["var(--track)", "rgba(0,113,227,0.18)", "rgba(0,113,227,0.38)", "rgba(16,185,129,0.5)", "rgba(16,185,129,0.72)", "rgba(16,185,129,0.95)"];
  return (
    <div className={cn("overflow-x-auto", className)}>
      <div className="grid gap-1.5" style={{ gridTemplateColumns: `56px repeat(${cols.length}, minmax(20px, 1fr))` }}>
        <div />
        {cols.map((c) => <div key={c} className="text-center text-[10px] text-ink-3">{c}</div>)}
        {rows.map((r) => (
          <Fragment key={r.label}>
            <div className="num flex items-center text-[11px] text-ink-3">{r.label}</div>
            {r.values.map((v, i) => (
              <div key={`${r.label}-${i}`} title={`${r.label}: ${v.toLocaleString("en-US")}`}
                className="aspect-square rounded-[4px]" style={{ background: bg[step(v)] }} />
            ))}
          </Fragment>
        ))}
      </div>
    </div>
  );
}
