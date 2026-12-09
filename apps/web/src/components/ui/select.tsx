"use client";
import * as React from "react";
import { Select as S } from "radix-ui";
import { Check, ChevronDown } from "lucide-react";
import { cn } from "@/lib/utils";

export function Select({ value, onValueChange, options, placeholder, className, ariaLabel }: {
  value?: string; onValueChange: (v: string) => void; options: { value: string; label: string }[]; placeholder?: string; className?: string; ariaLabel?: string;
}) {
  return (
    <S.Root value={value} onValueChange={onValueChange}>
      <S.Trigger aria-label={ariaLabel ?? placeholder} className={cn("inline-flex h-10 w-full items-center justify-between gap-2 rounded-[12px] border border-hairline bg-surface px-3 text-[14px] text-ink data-[placeholder]:text-ink-3", className)}>
        <S.Value placeholder={placeholder} />
        <S.Icon><ChevronDown size={16} strokeWidth={1.5} className="text-ink-3" /></S.Icon>
      </S.Trigger>
      <S.Portal>
        <S.Content position="popper" sideOffset={6} className="z-50 max-h-[300px] min-w-[var(--radix-select-trigger-width)] overflow-hidden rounded-[12px] border border-hairline bg-surface p-1 shadow-[0_10px_30px_rgba(0,0,0,0.08)]">
          <S.Viewport>
            {options.map((o) => (
              <S.Item key={o.value} value={o.value} className="relative flex cursor-default select-none items-center rounded-[8px] py-2 pl-8 pr-3 text-[14px] text-ink outline-none data-[highlighted]:bg-canvas">
                <S.ItemIndicator className="absolute left-2"><Check size={14} strokeWidth={1.5} className="text-primary" /></S.ItemIndicator>
                <S.ItemText>{o.label}</S.ItemText>
              </S.Item>
            ))}
          </S.Viewport>
        </S.Content>
      </S.Portal>
    </S.Root>
  );
}
