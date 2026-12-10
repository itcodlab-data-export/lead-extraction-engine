import Image from "next/image";
import { cn } from "@/lib/utils";

/**
 * SignalBrandLogo - "The Signal" mark (sky-blue + coral-red interlocked capsules)
 * with optional "by IT Cod Lab" sub-label. Crisp at any size (PNG asset, no upscale blur
 * beyond its 512px source) - used in TopGlassNav (compact) and the /login card (full stack).
 */
export function SignalBrandLogo({
  variant = "compact",
  className,
}: {
  variant?: "compact" | "stacked";
  className?: string;
}) {
  if (variant === "stacked") {
    return (
      <div className={cn("flex flex-col items-center gap-3", className)}>
        <Image src="/brand/signal-icon-square-512.png" alt="" width={64} height={64} preload className="h-16 w-16" />
        <div className="text-center">
          <div className="text-[28px] font-semibold tracking-[-0.025em] text-ink">The Signal</div>
          <div className="text-[13px] font-medium text-ink-2">by IT Cod Lab</div>
        </div>
      </div>
    );
  }
  return (
    <span className={cn("flex items-center gap-2", className)}>
      <Image src="/brand/signal-icon-square-512.png" alt="" width={22} height={22} preload className="h-[22px] w-[22px] shrink-0" />
      <span className="flex items-baseline gap-1.5 leading-none">
        <span className="text-[15px] font-semibold tracking-[-0.01em] text-ink">The Signal</span>
        <span className="hidden text-[11px] font-medium text-ink-2 sm:inline">by IT Cod Lab</span>
      </span>
    </span>
  );
}
