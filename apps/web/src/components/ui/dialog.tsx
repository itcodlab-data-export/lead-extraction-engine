"use client";
import * as React from "react";
import { Dialog as D } from "radix-ui";
import { X } from "lucide-react";
import { cn } from "@/lib/utils";

export const Dialog = D.Root;
export const DialogTrigger = D.Trigger;
export const DialogClose = D.Close;

export function DialogContent({ className, children, title, description, ...p }: React.ComponentProps<typeof D.Content> & { title: string; description?: string }) {
  return (
    <D.Portal>
      <D.Overlay className="fixed inset-0 z-40 bg-black/20 backdrop-blur-[2px]" />
      <D.Content className={cn("fixed left-1/2 top-1/2 z-50 max-h-[90vh] w-[calc(100vw-32px)] max-w-[480px] -translate-x-1/2 -translate-y-1/2 overflow-y-auto rounded-[16px] border border-hairline bg-surface p-6 shadow-[0_20px_60px_rgba(0,0,0,0.12)]", className)} {...p}>
        <div className="mb-5 flex items-start justify-between gap-4">
          <div>
            <D.Title className="text-[17px] font-semibold tracking-[-0.01em] text-ink">{title}</D.Title>
            {description ? <D.Description className="mt-1 text-[13px] text-ink-2">{description}</D.Description> : <D.Description className="sr-only">{title}</D.Description>}
          </div>
          <D.Close aria-label="Close" className="rounded-full p-1 text-ink-3 hover:bg-canvas hover:text-ink"><X size={18} strokeWidth={1.5} /></D.Close>
        </div>
        {children}
      </D.Content>
    </D.Portal>
  );
}
