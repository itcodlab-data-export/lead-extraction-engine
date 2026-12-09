import { cn } from "@/lib/utils";

export interface ArcNode { label: string; value: string; side: "left" | "right" }

/** Custom SVG curved arc meter: mint/sky aura, floating frosted stat nodes along the curve, bold centered tabular-nums metric. */
export function CurvedArcMeter({ percent, metric, caption, nodes, className }: {
  percent: number; metric: string; caption: string; nodes?: ArcNode[]; className?: string;
}) {
  const p = Math.max(0, Math.min(100, percent));
  const w = 320, h = 160, cx = w / 2, cy = 142, r = 112;
  const pt = (f: number) => { const t = Math.PI - Math.PI * f; return { x: cx + r * Math.cos(t), y: cy - r * Math.sin(t) }; };
  const end = pt(p / 100);
  const large = p / 100 > 0.5 ? 1 : 0;
  const left = (nodes ?? []).filter((n) => n.side === "left");
  const right = (nodes ?? []).filter((n) => n.side === "right");
  return (
    <div className={cn("relative", className)}>
      <svg viewBox={`0 0 ${w} ${h}`} className="w-full" role="img" aria-label={`${caption}: ${metric}`}>
        <defs>
          <linearGradient id="arc-grad" x1="0" y1="0" x2="1" y2="0">
            <stop offset="0%" stopColor="#14B8A6" /><stop offset="100%" stopColor="#0071E3" />
          </linearGradient>
          <radialGradient id="arc-aura" cx="50%" cy="100%" r="70%">
            <stop offset="0%" stopColor="rgba(16,185,129,0.14)" /><stop offset="100%" stopColor="rgba(16,185,129,0)" />
          </radialGradient>
        </defs>
        <ellipse cx={cx} cy={cy} rx={140} ry={26} fill="url(#arc-aura)" />
        <path d={`M ${cx - r} ${cy} A ${r} ${r} 0 0 1 ${cx + r} ${cy}`} fill="none" stroke="var(--track)" strokeWidth={14} strokeLinecap="round" />
        <path d={`M ${cx - r} ${cy} A ${r} ${r} 0 ${large} 1 ${end.x} ${end.y}`} fill="none" stroke="url(#arc-grad)" strokeWidth={14} strokeLinecap="round" />
        <circle cx={end.x} cy={end.y} r={7} fill="#fff" stroke="#0071E3" strokeWidth={3} />
      </svg>
      <div className="pointer-events-none absolute inset-0 flex flex-col justify-between px-1 pt-1">
        <div className="flex items-start justify-between">
          <div className="flex flex-col gap-2">{left.map((n) => <NodeTile key={n.label} n={n} />)}</div>
          <div className="flex flex-col items-end gap-2">{right.map((n) => <NodeTile key={n.label} n={n} />)}</div>
        </div>
      </div>
      <div className="-mt-3 text-center">
        <div className="num text-[34px] font-bold tracking-[-0.02em] text-ink">{metric}</div>
        <div className="text-[13px] text-ink-2">{caption}</div>
      </div>
    </div>
  );
}

function NodeTile({ n }: { n: ArcNode }) {
  return (
    <div className="glass-tile px-3 py-1.5 text-center">
      <div className="num text-[15px] font-semibold text-ink">{n.value}</div>
      <div className="text-[11px] text-ink-3">{n.label}</div>
    </div>
  );
}
