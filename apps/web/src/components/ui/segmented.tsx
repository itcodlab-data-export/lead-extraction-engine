"use client";
import { cn } from "@/lib/utils";

/** Apple-style segmented control. Built from styled native radio semantics via buttons in the ui layer. */
export function Segmented<T extends string>({ value, options, onChange, ariaLabel }: { value: T; options: { value: T; label: string }[]; onChange: (v: T) => void; ariaLabel: string }) {
  return (
    <div role="radiogroup" aria-label={ariaLabel} className="inline-flex rounded-[12px] bg-[#1D1D1F]/[0.05] p-1">
      {options.map((o) => (
        <button key={o.value} type="button" role="radio" aria-checked={value === o.value} onClick={() => onChange(o.value)}
          className={cn("h-8 rounded-[9px] px-4 text-[13px] font-medium transition-colors", value === o.value ? "bg-surface text-ink shadow-[var(--shadow)]" : "text-ink-2 hover:text-ink")}>
          {o.label}
        </button>
      ))}
    </div>
  );
}
