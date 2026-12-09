import * as React from "react";
import { cn } from "@/lib/utils";

export function Table({ className, ...p }: React.TableHTMLAttributes<HTMLTableElement>) {
  return <div className="w-full overflow-x-auto"><table className={cn("w-full border-collapse text-[14px]", className)} {...p} /></div>;
}
export function THead(p: React.HTMLAttributes<HTMLTableSectionElement>) { return <thead {...p} />; }
export function TBody(p: React.HTMLAttributes<HTMLTableSectionElement>) { return <tbody {...p} />; }
export function TR({ className, ...p }: React.HTMLAttributes<HTMLTableRowElement>) {
  return <tr className={cn("border-b border-hairline last:border-0", className)} {...p} />;
}
export function TH({ className, ...p }: React.ThHTMLAttributes<HTMLTableCellElement>) {
  return <th className={cn("whitespace-nowrap bg-white/40 px-4 py-3 text-left text-[12px] font-medium text-ink-3", className)} {...p} />;
}
export function TD({ className, ...p }: React.TdHTMLAttributes<HTMLTableCellElement>) {
  return <td className={cn("px-4 py-3 align-middle text-ink", className)} {...p} />;
}
