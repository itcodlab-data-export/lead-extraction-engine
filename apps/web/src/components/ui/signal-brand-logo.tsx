import { useId } from "react";
import { cn } from "@/lib/utils";

/**
 * SignalMark - "The Signal" mark (sky-blue + coral-red interlocked glass capsules) drawn as inline vector SVG, so it stays sharp at
 * 1x / 2x / 3x and at any size (the old 512px PNG was downscaled and looked soft on phones). Decorative: the visible text carries the name.
 */
export function SignalMark({ className }: { className?: string }) {
  const id = useId().replace(/:/g, "");
  return (
    <svg viewBox="0 0 512 512" aria-hidden="true" focusable="false" className={className} shapeRendering="geometricPrecision">
      <defs>
        <linearGradient id={`${id}b`} x1="0" y1="1" x2="1" y2="0">
          <stop offset="0" stopColor="#2FA8F5" />
          <stop offset="1" stopColor="#52BEF8" />
        </linearGradient>
        <linearGradient id={`${id}r`} x1="1" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#FF3030" />
          <stop offset="1" stopColor="#FF5050" />
        </linearGradient>
        <radialGradient id={`${id}g`} cx="0.5" cy="0.5" r="0.5">
          <stop offset="0" stopColor="#FFFFFF" stopOpacity="0.55" />
          <stop offset="1" stopColor="#FFFFFF" stopOpacity="0" />
        </radialGradient>
      </defs>
      <line x1="372" y1="212" x2="257" y2="327" stroke={`url(#${id}r)`} strokeWidth="160" strokeLinecap="round" />
      <line x1="140" y1="300" x2="255" y2="185" stroke={`url(#${id}b)`} strokeWidth="160" strokeLinecap="round" strokeOpacity="0.9" />
      <circle cx="255" cy="185" r="80" fill="#9AD8FB" fillOpacity="0.5" />
      <circle cx="257" cy="327" r="80" fill="#FF7A7A" fillOpacity="0.7" />
      <ellipse cx="256" cy="256" rx="58" ry="26" fill={`url(#${id}g)`} />
    </svg>
  );
}

/**
 * SignalBrandLogo - the official "The Signal - by IT Cod Lab" lock-up: compact in TopGlassNav, stacked on the /login card.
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
        <SignalMark className="h-16 w-16" />
        <div className="text-center">
          <div className="text-[28px] font-semibold tracking-[-0.025em] text-ink">The Signal</div>
          <div className="text-[13px] font-medium text-ink-2">by IT Cod Lab</div>
        </div>
      </div>
    );
  }
  return (
    <span className={cn("flex items-center gap-2", className)}>
      <SignalMark className="h-[22px] w-[22px] shrink-0" />
      <span className="flex items-baseline gap-1.5 leading-none">
        <span className="text-[15px] font-semibold tracking-[-0.01em] text-ink">The Signal</span>
        <span className="hidden text-[11px] font-medium text-ink-2 sm:inline">by IT Cod Lab</span>
      </span>
    </span>
  );
}
