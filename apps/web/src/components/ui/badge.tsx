import * as React from "react";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "@/lib/utils";

const badgeVariants = cva("inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-[12px] font-medium whitespace-nowrap", {
  variants: {
    tone: {
      neutral: "bg-white/70 backdrop-blur-sm ring-1 ring-[#E5E5EA]/80 text-ink-2",
      blue: "bg-[#0071E3]/10 text-[#0060C0]",
      green: "bg-[#10B981]/12 text-[#0E7B5F]",
      amber: "bg-[#F59E0B]/14 text-[#9A5B00]",
      red: "bg-[#EF4444]/10 text-[#C4251C]",
      outline: "bg-white/50 backdrop-blur-sm ring-1 ring-[#E5E5EA]/90 text-ink-2",
    },
  },
  defaultVariants: { tone: "neutral" },
});

export function Badge({ className, tone, ...p }: React.HTMLAttributes<HTMLSpanElement> & VariantProps<typeof badgeVariants>) {
  return <span className={cn(badgeVariants({ tone }), className)} {...p} />;
}
