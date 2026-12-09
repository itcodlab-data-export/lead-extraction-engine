"use client";
import * as React from "react";
import { DropdownMenu as M } from "radix-ui";
import { cn } from "@/lib/utils";

export const DropdownMenu = M.Root;
export const DropdownMenuTrigger = M.Trigger;
export function DropdownMenuContent({ className, ...p }: React.ComponentProps<typeof M.Content>) {
  return (
    <M.Portal>
      <M.Content sideOffset={6} className={cn("z-50 min-w-[180px] rounded-[12px] border border-hairline bg-surface p-1 shadow-[0_10px_30px_rgba(0,0,0,0.08)]", className)} {...p} />
    </M.Portal>
  );
}
export function DropdownMenuItem({ className, ...p }: React.ComponentProps<typeof M.Item>) {
  return <M.Item className={cn("flex cursor-default select-none items-center gap-2 rounded-[8px] px-3 py-2 text-[14px] text-ink outline-none data-[highlighted]:bg-canvas", className)} {...p} />;
}
export const DropdownMenuSeparator = () => <M.Separator className="my-1 h-px bg-hairline" />;
