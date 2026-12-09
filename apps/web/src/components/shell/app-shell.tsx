"use client";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";
import { BarChart3, Gauge, LayoutGrid, LogOut, Megaphone, Settings, Shield, Table2 } from "lucide-react";
import { api, token, type Me } from "@/lib/api";
import { cn } from "@/lib/utils";
import { SessionContext } from "./session";
import { Button } from "@/components/ui/button";

const NAV = [
  { href: "/", label: "Overview", icon: Gauge },
  { href: "/campaigns", label: "Campaigns", icon: Megaphone },
  { href: "/leads", label: "Leads", icon: Table2 },
  { href: "/integrations", label: "Integrations", icon: LayoutGrid },
  { href: "/insights", label: "Insights", icon: BarChart3 },
  { href: "/settings", label: "Settings", icon: Settings },
];

export function AppShell({ children }: { children: ReactNode }) {
  const [me, setMe] = useState<Me | null>(null);
  const path = usePathname();
  const router = useRouter();
  useEffect(() => {
    if (!token.get()) { router.replace("/login"); return; }
    api.me().then(setMe).catch(() => router.replace("/login"));
  }, [router]);
  const items = me?.role === "SUPER_ADMIN" ? [...NAV, { href: "/admin", label: "Admin", icon: Shield }] : NAV;
  const active = (h: string) => (h === "/" ? path === "/" : path.startsWith(h));
  if (!me) return <div className="min-h-screen bg-canvas" />;
  return (
    <SessionContext.Provider value={me}>
      <header className="sticky top-0 z-30 border-b border-hairline bg-white/80 backdrop-blur-xl">
        <div className="mx-auto flex h-14 max-w-[1240px] items-center gap-6 px-4 sm:px-8">
          <Link href="/" className="shrink-0 text-[15px] font-semibold tracking-[-0.01em] text-ink">The Signal</Link>
          <nav aria-label="Primary" className="hidden flex-1 items-center gap-1 lg:flex">
            {items.map(({ href, label }) => (
              <Link key={href} href={href} className={cn("rounded-[8px] px-3 py-1.5 text-[13px] font-medium transition-colors", active(href) ? "bg-[#1D1D1F]/[0.06] text-ink" : "text-ink-2 hover:text-ink")}>{label}</Link>
            ))}
          </nav>
          <div className="ml-auto flex items-center gap-2">
            <span className="hidden text-[12px] text-ink-3 sm:inline">{me.role.replace("_", " ").toLowerCase()}</span>
            <Button variant="ghost" size="icon" aria-label="Sign out" onClick={() => { token.set(null); router.replace("/login"); }}>
              <LogOut strokeWidth={1.5} />
            </Button>
          </div>
        </div>
        <nav aria-label="Sections" className="flex gap-1 overflow-x-auto border-t border-hairline px-3 py-2 lg:hidden">
          {items.map(({ href, label, icon: Icon }) => (
            <Link key={href} href={href} className={cn("flex shrink-0 items-center gap-1.5 rounded-[8px] px-3 py-1.5 text-[13px] font-medium", active(href) ? "bg-[#1D1D1F]/[0.06] text-ink" : "text-ink-2")}>
              <Icon size={15} strokeWidth={1.5} />{label}
            </Link>
          ))}
        </nav>
      </header>
      <main className="mx-auto w-full max-w-[1240px] px-4 py-8 sm:px-8 sm:py-10">{children}</main>
    </SessionContext.Provider>
  );
}
