"use client";
import * as React from "react";
import { ScrollArea as S } from "radix-ui";
import { cn } from "@/lib/utils";

export function ScrollArea({ className, children }: { className?: string; children: React.ReactNode }) {
  return (
    <S.Root className={cn("overflow-hidden", className)}>
      <S.Viewport className="h-full w-full">{children}</S.Viewport>
      <S.Scrollbar orientation="vertical" className="flex w-2 p-0.5"><S.Thumb className="flex-1 rounded-full bg-[#1D1D1F]/15" /></S.Scrollbar>
    </S.Root>
  );
}
