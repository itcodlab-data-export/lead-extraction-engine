"use client";
import * as React from "react";
import { Command as C } from "cmdk";
import { Search } from "lucide-react";
import { cn } from "@/lib/utils";

export function Command({ className, ...p }: React.ComponentProps<typeof C>) {
  return <C className={cn("overflow-hidden rounded-[12px] border border-hairline bg-surface", className)} {...p} />;
}
export function CommandInput(p: React.ComponentProps<typeof C.Input>) {
  return (
    <div className="flex items-center gap-2 border-b border-hairline px-3">
      <Search size={16} strokeWidth={1.5} className="text-ink-3" />
      <C.Input className="h-10 w-full bg-transparent text-[14px] text-ink placeholder:text-ink-3 focus:outline-none" {...p} />
    </div>
  );
}
export const CommandList = (p: React.ComponentProps<typeof C.List>) => <C.List className="max-h-[260px] overflow-y-auto p-1" {...p} />;
export const CommandEmpty = (p: React.ComponentProps<typeof C.Empty>) => <C.Empty className="px-3 py-6 text-center text-[13px] text-ink-3" {...p} />;
export function CommandItem({ className, ...p }: React.ComponentProps<typeof C.Item>) {
  return <C.Item className={cn("flex cursor-default items-center gap-2 rounded-[8px] px-3 py-2 text-[14px] text-ink data-[selected=true]:bg-canvas", className)} {...p} />;
}
