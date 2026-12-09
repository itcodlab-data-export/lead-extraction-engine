import type { LucideIcon } from "lucide-react";
import { cn } from "@/lib/utils";

/** Standardized list row: 36x36 dark icon badge, bold title + muted tabular-nums metadata, 6-bar static health meter, relative timestamp. */
export function CompactStatusRow({ icon: Icon, title, meta, health, timestamp, onClick, className }: {
  icon: LucideIcon; title: string; meta: string; health: number; timestamp: string; onClick?: () => void; className?: string;
}) {
  const bars = 6;
  const lit = Math.round((Math.max(0, Math.min(100, health)) / 100) * bars);
  const Tag = onClick ? "button" : "div";
  return (
    <Tag onClick={onClick} className={cn("flex w-full items-center gap-3 rounded-[14px] px-2 py-2.5 text-left transition-colors", onClick ? "hover:bg-white/60" : "", className)}>
      <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-[#1F2937] text-white"><Icon size={16} strokeWidth={1.5} /></span>
      <span className="min-w-0 flex-1">
        <span className="block truncate text-[14px] font-semibold text-ink">{title}</span>
        <span className="num block truncate text-[12px] text-ink-3">{meta}</span>
      </span>
      <span aria-hidden className="hidden items-end gap-[3px] sm:flex">
        {Array.from({ length: bars }).map((_, i) => (
          <span key={i} className="w-[3px] rounded-full" style={{ height: 4 + i * 2, background: i < lit ? "#10B981" : "var(--track)" }} />
        ))}
      </span>
      <span className="num shrink-0 whitespace-nowrap text-[12px] text-ink-3">{timestamp}</span>
    </Tag>
  );
}
