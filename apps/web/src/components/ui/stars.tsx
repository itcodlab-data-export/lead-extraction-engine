"use client";
import { Star } from "lucide-react";

export function Stars({ value, onChange }: { value: number | null; onChange?: (v: number) => void }) {
  return (
    <div className="flex items-center gap-0.5" role="radiogroup" aria-label="Rating">
      {[1, 2, 3, 4, 5].map((n) => (
        <button key={n} type="button" role="radio" aria-checked={value === n} aria-label={`${n} star${n > 1 ? "s" : ""}`} disabled={!onChange}
          onClick={() => onChange?.(n)} className="rounded p-0.5 disabled:cursor-default">
          <Star size={16} strokeWidth={1.5} className={(value ?? 0) >= n ? "fill-[#FF9F0A] text-[#FF9F0A]" : "text-[#C7C7CC]"} />
        </button>
      ))}
    </div>
  );
}
