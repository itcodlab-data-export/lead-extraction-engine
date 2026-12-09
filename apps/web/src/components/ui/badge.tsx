import * as React from "react";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "@/lib/utils";

const badgeVariants = cva("inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-[12px] font-medium whitespace-nowrap", {
  variants: {
    tone: {
      neutral: "bg-[#1D1D1F]/[0.05] text-ink-2",
      blue: "bg-[#0071E3]/10 text-[#0060C0]",
      green: "bg-[#34C759]/12 text-[#1E7B36]",
      amber: "bg-[#FF9F0A]/14 text-[#9A5B00]",
      red: "bg-[#FF3B30]/10 text-[#C4251C]",
      outline: "border border-hairline text-ink-2",
    },
  },
  defaultVariants: { tone: "neutral" },
});

export function Badge({ className, tone, ...p }: React.HTMLAttributes<HTMLSpanElement> & VariantProps<typeof badgeVariants>) {
  return <span className={cn(badgeVariants({ tone }), className)} {...p} />;
}
