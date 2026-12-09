import Link from "next/link";
import type { LucideIcon } from "lucide-react";
import { Button } from "@/components/ui/button";

/** Zero-data state inside a GlassCard, linking directly to the relevant setup route. */
export function GlassEmptyState({ icon: Icon, title, hint, ctaLabel, ctaHref }: {
  icon: LucideIcon; title: string; hint?: string; ctaLabel?: string; ctaHref?: string;
}) {
  return (
    <div className="flex flex-col items-center justify-center gap-2 py-10 text-center">
      <span className="glass-tile flex h-11 w-11 items-center justify-center text-ink-3"><Icon size={18} strokeWidth={1.5} /></span>
      <p className="text-[14px] font-medium text-ink">{title}</p>
      {hint ? <p className="max-w-[320px] text-[13px] text-ink-2">{hint}</p> : null}
      {ctaLabel && ctaHref ? <Button asChild size="sm" variant="secondary" className="mt-1"><Link href={ctaHref}>{ctaLabel}</Link></Button> : null}
    </div>
  );
}
