"use client";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";
import { Bell, LayoutGrid, LogOut, Megaphone, Radar, Settings as Gear, Shield, SlidersHorizontal, Table2 } from "lucide-react";
import { api, token, type Me } from "@/lib/api";
import { cn } from "@/lib/utils";
import { SessionContext } from "./session";
import { Button } from "@/components/ui/button";

/** TopGlassNav - sticky frosted bar, pill tabs, tenant pill, static bell, gear shortcut, user menu. */
const NAV = [
  { href: "/", label: "Overview", icon: Radar },
  { href: "/campaigns", label: "Campaigns", icon: Megaphone },
  { href: "/leads", label: "Leads", icon: Table2 },
  { href: "/integrations", label: "Integrations", icon: LayoutGrid },
  { href: "/insights", label: "Insights", icon: SlidersHorizontal },
  { href: "/settings", label: "Settings", icon: Gear },
];

export function AppShell({ children }: { children: ReactNode }) {
  const [me, setMe] = useState<Me | null>(null);
  const [workspace, setWorkspace] = useState<string | null>(null);
  const path = usePathname();
  const router = useRouter();
  useEffect(() => {
    if (!token.get()) { router.replace("/login"); return; }
    api.me().then(setMe).catch(() => router.replace("/login"));
  }, [router]);
  useEffect(() => { if (me) api.overview().then((o) => setWorkspace(o.workspace)).catch(() => undefined); }, [me]);
  const items = me?.role === "SUPER_ADMIN" ? [...NAV, { href: "/admin", label: "Admin", icon: Shield }] : NAV;
  const active = (h: string) => (h === "/" ? path === "/" : path.startsWith(h));
  if (!me) return <div className="min-h-screen bg-canvas" />;
  return (
    <SessionContext.Provider value={me}>
      <div className="ambient-wash" aria-hidden />
      <header className="glass-bar sticky top-0 z-30 border-b border-[#E5E5EA]/80">
        <div className="mx-auto flex h-16 max-w-[1240px] items-center gap-4 px-4 sm:px-8">
          <Link href="/" className="flex shrink-0 items-center gap-2 text-[15px] font-semibold tracking-[-0.01em] text-ink">
            <svg width="18" height="18" viewBox="0 0 18 18" aria-hidden><circle cx="9" cy="9" r="7" fill="none" stroke="#0071E3" strokeWidth="2" /><circle cx="9" cy="9" r="2.4" fill="#0071E3" /></svg>
            The Signal
          </Link>
          <nav aria-label="Primary" className="hidden flex-1 items-center justify-center gap-1 lg:flex">
            {items.map(({ href, label }) => (
              <Link key={href} href={href}
                className={cn("rounded-full px-3.5 py-1.5 text-[13px] font-medium transition-colors",
                  active(href) ? "bg-[#0071E3]/10 text-[#0060C0] ring-1 ring-[#0071E3]/15" : "text-ink-2 hover:bg-white/60 hover:text-ink")}>
                {label}
              </Link>
            ))}
          </nav>
          <div className="ml-auto flex items-center gap-2">
            {workspace ? <span className="glass-tile hidden px-3 py-1 text-[12px] font-medium text-ink-2 sm:inline-flex" data-testid="tenant-pill">{workspace}</span> : null}
            <span aria-label="Notifications" className="glass-tile flex h-9 w-9 items-center justify-center text-ink-2"><Bell size={16} strokeWidth={1.5} /></span>
            <Link href="/settings" aria-label="Settings shortcut" className="glass-tile hidden h-9 w-9 items-center justify-center text-ink-2 hover:text-ink sm:flex"><Gear size={16} strokeWidth={1.5} /></Link>
            <Button variant="ghost" size="icon" aria-label="Sign out" onClick={() => { token.set(null); router.replace("/login"); }}>
              <LogOut strokeWidth={1.5} />
            </Button>
          </div>
        </div>
        <nav aria-label="Sections" className="flex gap-1.5 overflow-x-auto px-3 pb-2.5 lg:hidden">
          {items.map(({ href, label, icon: Icon }) => (
            <Link key={href} href={href}
              className={cn("flex min-h-[44px] shrink-0 items-center gap-1.5 rounded-full px-3.5 text-[13px] font-medium",
                active(href) ? "bg-[#0071E3]/10 text-[#0060C0] ring-1 ring-[#0071E3]/15" : "glass-tile text-ink-2")}>
              <Icon size={15} strokeWidth={1.5} />{label}
            </Link>
          ))}
        </nav>
      </header>
      <main className="mx-auto w-full max-w-[1240px] px-4 py-8 sm:px-8 sm:py-10">{children}</main>
    </SessionContext.Provider>
  );
}
