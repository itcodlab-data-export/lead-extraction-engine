import { cn } from "@/lib/utils";

export interface GaugeFooterStat { label: string; value: string }

/** Thick rounded-cap semi-circular SVG arc, Blue -> Mint gradient, a STATIC solid round end-cap (zero animation), 3-column footer stats. */
export function SemiCircleGauge({ percent, metric, caption, footer, className }: {
  percent: number; metric: string; caption: string; footer?: GaugeFooterStat[]; className?: string;
}) {
  const p = Math.max(0, Math.min(100, percent));
  const w = 300, h = 150, cx = w / 2, cy = 134, r = 104;
  const pt = (f: number) => { const t = Math.PI - Math.PI * f; return { x: cx + r * Math.cos(t), y: cy - r * Math.sin(t) }; };
  const end = pt(p / 100);
  const large = p / 100 > 0.5 ? 1 : 0;
  return (
    <div className={cn(className)}>
      <svg viewBox={`0 0 ${w} ${h}`} className="w-full" role="img" aria-label={`${caption}: ${metric}`}>
        <defs>
          <linearGradient id="gauge-grad" x1="0" y1="0" x2="1" y2="0">
            <stop offset="0%" stopColor="#0071E3" /><stop offset="100%" stopColor="#10B981" />
          </linearGradient>
        </defs>
        <path d={`M ${cx - r} ${cy} A ${r} ${r} 0 0 1 ${cx + r} ${cy}`} fill="none" stroke="var(--track)" strokeWidth={14} strokeLinecap="round" />
        <path d={`M ${cx - r} ${cy} A ${r} ${r} 0 ${large} 1 ${end.x} ${end.y}`} fill="none" stroke="url(#gauge-grad)" strokeWidth={14} strokeLinecap="round" />
        <circle cx={end.x} cy={end.y} r={9} fill="#0071E3" stroke="#fff" strokeWidth={3} />
      </svg>
      <div className="-mt-6 text-center">
        <div className="num text-[30px] font-bold tracking-[-0.02em] text-ink">{metric}</div>
        <div className="text-[13px] text-ink-2">{caption}</div>
      </div>
      {footer?.length ? (
        <div className="mt-4 grid grid-cols-3 gap-2 border-t border-[#E5E5EA]/70 pt-4">
          {footer.map((f) => (
            <div key={f.label} className="text-center">
              <div className="num text-[16px] font-semibold text-ink">{f.value}</div>
              <div className="text-[11px] text-ink-3">{f.label}</div>
            </div>
          ))}
        </div>
      ) : null}
    </div>
  );
}
