"use client";
import * as React from "react";
import { Dialog as D } from "radix-ui";
import { X } from "lucide-react";
import { cn } from "@/lib/utils";

export const Sheet = D.Root;

export function SheetContent({ className, children, title, ...p }: React.ComponentProps<typeof D.Content> & { title: string }) {
  return (
    <D.Portal>
      <D.Overlay className="fixed inset-0 z-40 bg-black/10 backdrop-blur-sm" />
      <D.Content data-testid="sheet" className={cn("fixed inset-y-0 right-0 z-50 flex w-full max-w-[460px] flex-col bg-white/85 backdrop-blur-2xl border-l border-white/90 shadow-[0_0_60px_rgba(17,24,39,0.12)]", className)} {...p}>
        <div className="flex items-center justify-between border-b border-[#E5E5EA]/80 px-6 py-4">
          <D.Title className="truncate text-[17px] font-semibold text-ink">{title}</D.Title>
          <D.Description className="sr-only">{title}</D.Description>
          <D.Close aria-label="Close" className="rounded-full p-1 text-ink-3 hover:bg-canvas hover:text-ink"><X size={18} strokeWidth={1.5} /></D.Close>
        </div>
        <div className="flex-1 overflow-y-auto px-6 py-5">{children}</div>
      </D.Content>
    </D.Portal>
  );
}
