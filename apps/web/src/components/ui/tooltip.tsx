"use client";
import * as React from "react";
import { Tooltip as T } from "radix-ui";

export function Tip({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <T.Provider delayDuration={300}>
      <T.Root>
        <T.Trigger asChild>{children}</T.Trigger>
        <T.Portal>
          <T.Content sideOffset={6} className="z-50 max-w-[260px] rounded-[8px] bg-[#1D1D1F] px-2.5 py-1.5 text-[12px] text-white">{label}</T.Content>
        </T.Portal>
      </T.Root>
    </T.Provider>
  );
}
