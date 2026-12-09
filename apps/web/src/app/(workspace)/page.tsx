"use client";
import Link from "next/link";
import { api } from "@/lib/api";
import { useApi } from "@/lib/use-api";
import { fmtNum } from "@/lib/utils";
import { PageHeader, ErrorNote } from "@/components/shell/page-header";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Progress } from "@/components/ui/progress";
import { Stat } from "@/components/ui/stat";
import { Skeleton } from "@/components/ui/skeleton";
import { StatusPill } from "@/components/ui/status-pill";
import { Button } from "@/components/ui/button";

export default function OverviewPage() {
  const ov = useApi(api.overview);
  const camps = useApi(api.campaigns);
  const o = ov.data;
  const total = o ? Math.max(o.credits.balance, 1) : 1;
  return (
    <>
      <PageHeader title="Overview" subtitle={o ? `${o.workspace ?? "Workspace"} · ${o.industry?.replace(/_/g, " ") ?? ""}` : undefined}
        actions={<Button asChild><Link href="/campaigns">New campaign</Link></Button>} />
      <ErrorNote error={ov.error} />
      <Card className="mb-6" data-testid="credit-bar">
        <CardHeader><div><CardTitle>Credits</CardTitle><CardDescription>One credit per delivered lead. Rejected and skipped items cost nothing.</CardDescription></div></CardHeader>
        <CardContent>
          {o ? (
            <>
              <div className="grid grid-cols-2 gap-6 sm:grid-cols-3">
                <Stat label="Available" value={fmtNum(o.credits.available)} />
                <Stat label="Reserved" value={fmtNum(o.credits.reserved)} hint="Held by running campaigns" />
                <Stat label="Balance" value={fmtNum(o.credits.balance)} className="hidden sm:block" />
              </div>
              <div className="mt-5 flex h-2 w-full overflow-hidden rounded-full bg-hairline" aria-label="Available versus reserved credits">
                <div className="h-full bg-primary" style={{ width: `${(o.credits.available / total) * 100}%` }} />
                <div className="h-full bg-[#0071E3]/30" style={{ width: `${(o.credits.reserved / total) * 100}%` }} />
              </div>
            </>
          ) : <Skeleton className="h-24" />}
        </CardContent>
      </Card>
      <div className="mb-6 grid gap-6 md:grid-cols-3">
        <Card><CardContent className="pt-6"><Stat label="Active campaigns" value={o ? fmtNum(o.active_campaigns) : "—"} hint={o ? `Limit ${o.quota.max_concurrent_campaigns} at a time` : undefined} /></CardContent></Card>
        <Card><CardContent className="pt-6"><Stat label="0-credit skips (30 days)" value={o ? fmtNum(o.zero_credit_skips_30d) : "—"} hint="Leads held by 30-day exclusivity or already delivered" /></CardContent></Card>
        <Card>
          <CardContent className="pt-6">
            <Stat label="Used today" value={o ? `${fmtNum(o.quota.consumed_today)} / ${fmtNum(o.quota.daily_credit_cap)}` : "—"} hint={o ? `${o.quota.tier.toLowerCase()} plan` : undefined} />
            {o ? <Progress className="mt-4" label="Daily quota used" value={(o.quota.consumed_today / Math.max(o.quota.daily_credit_cap, 1)) * 100} /> : null}
          </CardContent>
        </Card>
      </div>
      <Card>
        <CardHeader><div><CardTitle>Recent campaigns</CardTitle><CardDescription>Live state of your latest runs</CardDescription></div>
          <Button variant="link" asChild><Link href="/campaigns">View all</Link></Button></CardHeader>
        <CardContent>
          {camps.data?.length ? (
            <ul className="divide-y divide-hairline">
              {camps.data.slice(0, 5).map((c) => (
                <li key={c.id} className="flex items-center justify-between gap-4 py-3">
                  <div className="min-w-0"><div className="truncate text-[14px] font-medium text-ink">{c.name}</div>
                    <div className="num text-[12px] text-ink-3">{fmtNum(c.accepted)} accepted · {fmtNum(c.rejected)} rejected</div></div>
                  <StatusPill state={c.state} />
                </li>
              ))}
            </ul>
          ) : <p className="py-6 text-center text-[14px] text-ink-3">{camps.loading ? "Loading…" : "No campaigns yet."}</p>}
        </CardContent>
      </Card>
    </>
  );
}
