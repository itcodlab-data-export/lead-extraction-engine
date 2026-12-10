"use client";
import Link from "next/link";
import { Megaphone, Sheet as SheetIcon, Zap } from "lucide-react";
import { api } from "@/lib/api";
import { useApi } from "@/lib/use-api";
import { fmtNum, fmtRelative } from "@/lib/utils";
import { PageHeader, ErrorNote } from "@/components/shell/page-header";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Button } from "@/components/ui/button";
import { CurvedArcMeter, type ArcNode } from "@/components/ui/curved-arc-meter";
import { FolderFlowStrip } from "@/components/ui/folder-flow-strip";
import { CapsuleBarChart } from "@/components/ui/capsule-bar-chart";
import { SemiCircleGauge } from "@/components/ui/semi-circle-gauge";
import { MicroTileHeatmap } from "@/components/ui/micro-tile-heatmap";
import { CompactStatusRow } from "@/components/ui/compact-status-row";
import { GlassEmptyState } from "@/components/ui/glass-empty-state";
import { Badge } from "@/components/ui/badge";
import { Users } from "lucide-react";

function toWeekGrid(series: { day: string; accepted: number }[]) {
  const DOW = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
  const weeks = Math.max(1, Math.ceil(series.length / 7));
  return DOW.map((label, r) => ({ label, values: Array.from({ length: weeks }, (_, c) => series[c * 7 + r]?.accepted ?? 0) }));
}

export default function OverviewPage() {
  const ov = useApi(api.overview);
  const camps = useApi(api.campaigns);
  const ins = useApi(api.insights);
  const clients = useApi(api.clients);
  const o = ov.data;
  const stages = ins.data?.stages ?? [];
  const stageTotal = stages.reduce((s, x) => s + x.n, 0) || 1;
  const lost = stages.find((s) => s.stage === "Lost")?.n ?? 0;
  const healthPct = stageTotal ? Math.round(((stageTotal - lost) / stageTotal) * 100) : 0;
  const nodes: ArcNode[] = stages.slice(0, 4).map((s, i) => ({ label: s.stage, value: fmtNum(s.n), side: i % 2 === 0 ? "left" : "right" }));
  const series = ins.data?.series ?? [];
  const last7 = series.slice(-7).map((s) => ({ label: s.day.slice(8), value: s.accepted }));
  const weekSum = series.slice(-7).reduce((s, x) => s + x.accepted, 0);
  const grid = toWeekGrid(series);
  const used = o ? Math.max(0, o.credits.balance - o.credits.available) : 0;
  return (
    <>
      <PageHeader title="Overview" subtitle={o ? `${o.workspace ?? "Workspace"} · ${o.industry?.replace(/_/g, " ") ?? ""}` : undefined}
        actions={<Button asChild><Link href="/campaigns">New campaign</Link></Button>} />
      <ErrorNote error={ov.error ?? ins.error} />
      <div className="grid gap-5 lg:grid-cols-3">
        <Card className="lg:col-span-1">
          <CardHeader><div><CardTitle>Lead Pipeline Health</CardTitle><CardDescription>Share of leads still active across your stages.</CardDescription></div></CardHeader>
          <CardContent>{ins.data ? <CurvedArcMeter percent={healthPct} metric={`${healthPct}%`} caption="Pipeline health" nodes={nodes} /> : <Skeleton className="h-[150px]" />}</CardContent>
        </Card>
        <Card className="lg:col-span-2">
          <CardHeader><div><CardTitle>Credits &amp; Lead Flow</CardTitle><CardDescription>Allocated balance moving to available and used credits.</CardDescription></div></CardHeader>
          <CardContent>{o ? (
            <FolderFlowStrip
              left={{ label: "Allocated", value: fmtNum(o.credits.balance), hint: `${fmtNum(o.credits.balance)} total` }}
              center={{ label: "Available Credits", value: fmtNum(o.credits.available), hint: `${fmtNum(o.credits.available)} available` }}
              right={{ label: "Used", value: fmtNum(used), hint: `${fmtNum(used)} used` }} />
          ) : <Skeleton className="h-28" />}</CardContent>
        </Card>
      </div>
      <div className="mt-5 grid gap-5 lg:grid-cols-3">
        <Card>
          <CardHeader><div><CardTitle>Delivery Throughput</CardTitle><CardDescription>Accepted leads, last 7 days</CardDescription></div></CardHeader>
          <CardContent>{ins.data ? (last7.length ? <CapsuleBarChart bars={last7} /> : <GlassEmptyState icon={Zap} title="No deliveries yet" hint="Run a campaign to see daily throughput here." ctaLabel="Open Campaigns" ctaHref="/campaigns" />) : <Skeleton className="h-32" />}</CardContent>
        </Card>
        <Card>
          <CardHeader><div><CardTitle>Monthly Quota</CardTitle><CardDescription>Daily credit cap usage</CardDescription></div></CardHeader>
          <CardContent>{o ? (
            <SemiCircleGauge percent={(o.quota.consumed_today / Math.max(o.quota.daily_credit_cap, 1)) * 100}
              metric={fmtNum(o.quota.consumed_today)} caption={`of ${fmtNum(o.quota.daily_credit_cap)} daily cap`}
              footer={[{ label: "Today", value: fmtNum(o.quota.consumed_today) }, { label: "This week", value: fmtNum(weekSum) }, { label: "Active", value: `${o.active_campaigns}/${o.quota.max_concurrent_campaigns}` }]} />
          ) : <Skeleton className="h-28" />}</CardContent>
        </Card>
        <Card>
          <CardHeader><div><CardTitle>Activity Heatmap</CardTitle><CardDescription>Accepted leads by day</CardDescription></div></CardHeader>
          <CardContent>{ins.data ? <MicroTileHeatmap rows={grid} cols={grid[0]?.values.map((_, i) => `W${i + 1}`) ?? []} /> : <Skeleton className="h-32" />}</CardContent>
        </Card>
      </div>
      {clients.data?.length ? (
        <Card className="mt-5">
          <CardHeader><div><CardTitle>Clients</CardTitle><CardDescription>Jump to a customer&apos;s own leads</CardDescription></div></CardHeader>
          <CardContent className="flex flex-wrap gap-2">
            {clients.data.map((cl) => (
              <Link key={cl.id} href={`/leads?client=${cl.id}`}>
                <Badge tone="outline" className="gap-1.5 px-3 py-1.5 text-[13px] hover:bg-canvas"><Users size={12} strokeWidth={1.5} />{cl.name}</Badge>
              </Link>
            ))}
          </CardContent>
        </Card>
      ) : null}
      <div className="mt-5 grid gap-5 lg:grid-cols-3">
        <Card className="lg:col-span-1">
          <CardHeader><div><CardTitle>Quick Actions</CardTitle><CardDescription>Keep signals moving</CardDescription></div></CardHeader>
          <CardContent className="flex flex-col gap-2">
            <Button asChild variant="secondary" className="justify-start"><Link href="/campaigns"><Megaphone strokeWidth={1.5} />Open Campaigns</Link></Button>
            <Button asChild variant="secondary" className="justify-start"><Link href="/integrations"><SheetIcon strokeWidth={1.5} />Connect Sheets</Link></Button>
            <Button asChild variant="secondary" className="justify-start"><Link href="/settings"><Zap strokeWidth={1.5} />Configure lead source →</Link></Button>
          </CardContent>
        </Card>
        <Card className="lg:col-span-2">
          <CardHeader><div><CardTitle>Recent runs &amp; syncs</CardTitle><CardDescription>Live state of your latest campaigns</CardDescription></div>
            <Button variant="link" asChild><Link href="/campaigns">View all</Link></Button></CardHeader>
          <CardContent className="flex flex-col gap-1">
            {camps.data?.length ? camps.data.slice(0, 6).map((c) => {
              const total = c.accepted + c.rejected + c.dlq;
              return (
                <CompactStatusRow key={c.id} icon={Megaphone} title={c.name}
                  meta={`${fmtNum(c.accepted)} accepted · ${fmtNum(c.rejected)} rejected`}
                  health={total ? (c.accepted / total) * 100 : 0} timestamp={fmtRelative(c.created_at)} />
              );
            }) : <GlassEmptyState icon={Megaphone} title={camps.loading ? "Loading…" : "No campaigns yet"} hint="Start a campaign to see live runs and syncs here." ctaLabel="New campaign" ctaHref="/campaigns" />}
          </CardContent>
        </Card>
      </div>
    </>
  );
}
