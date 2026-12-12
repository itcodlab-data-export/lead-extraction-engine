"use client";
import { api, DROP_LABELS } from "@/lib/api";
import { fmtNum } from "@/lib/utils";
import { Stat } from "@/components/ui/stat";
import { useApi } from "@/lib/use-api";
import { PageHeader, ErrorNote } from "@/components/shell/page-header";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import { Progress } from "@/components/ui/progress";
import { CurvedArcMeter, type ArcNode } from "@/components/ui/curved-arc-meter";
import { SemiCircleGauge } from "@/components/ui/semi-circle-gauge";
import { CapsuleBarChart } from "@/components/ui/capsule-bar-chart";
import { MicroTileHeatmap } from "@/components/ui/micro-tile-heatmap";

function toWeekGrid(series: { day: string; accepted: number }[]) {
  const DOW = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
  const weeks = Math.max(1, Math.ceil(series.length / 7));
  return DOW.map((label, r) => ({ label, values: Array.from({ length: weeks }, (_, c) => series[c * 7 + r]?.accepted ?? 0) }));
}

export default function InsightsPage() {
  const d = useApi(api.insights);
  const qa = useApi(api.qaMetrics);
  const qaChecked = qa.data ? qa.data.total - qa.data.leads.unchecked : 0;
  const qaReasons = qa.data?.reasons.slice(0, 6) ?? [];
  const qaReasonMax = Math.max(1, ...qaReasons.map((r) => r.n));
  const learned = qa.data ? Object.values(qa.data.patterns).reduce((s, p) => s + p.auto_active, 0) : 0;
  const series = d.data?.series ?? [];
  const reasons = (d.data?.reasons ?? []).map((r) => ({ reason: (r.reason ?? "other").toLowerCase().replace(/_/g, " "), n: r.n }));
  const stages = d.data?.stages ?? [];
  const acceptedTotal = series.reduce((s, x) => s + x.accepted, 0);
  const rejectedTotal = series.reduce((s, x) => s + x.rejected, 0);
  const acceptRate = acceptedTotal + rejectedTotal ? Math.round((acceptedTotal / (acceptedTotal + rejectedTotal)) * 100) : 0;
  const won = stages.find((s) => s.stage === "Won")?.n ?? 0;
  const stageTotal = stages.reduce((s, x) => s + x.n, 0) || 1;
  const winRate = Math.round((won / stageTotal) * 100);
  const reasonMax = Math.max(1, ...reasons.map((r) => r.n));
  const arcNodes: ArcNode[] = stages.slice(0, 4).map((s, i) => ({ label: s.stage, value: s.n.toLocaleString("en-US"), side: i % 2 === 0 ? "left" : "right" }));
  const grid = toWeekGrid(series);
  const q = d.data?.quality;
  const drops = d.data?.drop_reasons ?? [];
  const dropMax = Math.max(1, ...drops.map((x) => x.n));
  const last14 = series.slice(-14).map((s) => ({ label: s.day.slice(8), value: s.accepted }));
  return (
    <>
      <PageHeader title="Insights" subtitle="Your workspace, your industry, the platform" />
      <ErrorNote error={d.error} />
      <div className="grid gap-5 lg:grid-cols-2">
        <Card>
          <CardHeader><div><CardTitle>Acceptance rate</CardTitle><CardDescription>Accepted vs rejected, last 30 days</CardDescription></div></CardHeader>
          <CardContent>{d.data ? <CurvedArcMeter percent={acceptRate} metric={`${acceptRate}%`} caption="Accepted of all delivered" nodes={arcNodes} /> : <Skeleton className="h-[150px]" />}</CardContent>
        </Card>
        <Card>
          <CardHeader><div><CardTitle>Win rate</CardTitle><CardDescription>Leads marked Won across your pipeline</CardDescription></div></CardHeader>
          <CardContent>{d.data ? (
            <SemiCircleGauge percent={winRate} metric={`${winRate}%`} caption="of leads won"
              footer={[{ label: "Won", value: won.toLocaleString("en-US") }, { label: "Total", value: stageTotal.toLocaleString("en-US") }, { label: "Stages", value: String(stages.length) }]} />
          ) : <Skeleton className="h-28" />}</CardContent>
        </Card>
        <Card>
          <CardHeader><div><CardTitle>Daily deliveries</CardTitle><CardDescription>Accepted leads, last 14 days</CardDescription></div></CardHeader>
          <CardContent>{d.data ? <CapsuleBarChart bars={last14} /> : <Skeleton className="h-32" />}</CardContent>
        </Card>
        <Card>
          <CardHeader><div><CardTitle>Cadence heatmap</CardTitle><CardDescription>Accepted leads by day</CardDescription></div></CardHeader>
          <CardContent>{d.data ? <MicroTileHeatmap rows={grid} cols={grid[0]?.values.map((_, i) => `W${i + 1}`) ?? []} /> : <Skeleton className="h-32" />}</CardContent>
        </Card>
        <Card>
          <CardHeader><div><CardTitle>Why items were skipped</CardTitle><CardDescription>Rejected items cost 0 credits</CardDescription></div></CardHeader>
          <CardContent className="space-y-3">
            {reasons.length ? reasons.map((r) => (
              <div key={r.reason}>
                <div className="mb-1 flex justify-between text-[13px]"><span className="text-ink-2">{r.reason}</span><span className="num text-ink">{r.n}</span></div>
                <Progress value={(r.n / reasonMax) * 100} />
              </div>
            )) : <p className="text-[14px] text-ink-2">No rejections yet.</p>}
          </CardContent>
        </Card>
        <Card>
          <CardHeader><div><CardTitle>Lead quality</CardTitle><CardDescription>Every saved lead, scored on ICP fit, intent freshness and contactability</CardDescription></div></CardHeader>
          <CardContent>{q ? (
            <div className="grid grid-cols-2 gap-5 sm:grid-cols-4" data-testid="insights-quality">
              <Stat label="Hot (75+)" value={fmtNum(q.hot)} /><Stat label="Warm (60-74)" value={fmtNum(q.warm)} />
              <Stat label="MX verified" value={fmtNum(q.mx_verified)} /><Stat label="Average score" value={q.avg_score == null ? "—" : String(q.avg_score)} />
              <Stat label="Phone only" value={fmtNum(q.phone_only)} /><Stat label="Public thread" value={fmtNum(q.public_thread)} />
              <Stat label="B2B" value={fmtNum(q.b2b)} /><Stat label="B2C" value={fmtNum(q.b2c)} />
            </div>
          ) : d.data ? <p className="text-[14px] text-ink-2">No scored leads yet.</p> : <Skeleton className="h-32" />}</CardContent>
        </Card>
        <Card>
          <CardHeader><div><CardTitle>Why candidates were dropped</CardTitle><CardDescription>Finished runs, last 30 days</CardDescription></div></CardHeader>
          <CardContent className="space-y-3" data-testid="insights-drops">
            {drops.length ? drops.map((x) => (
              <div key={x.reason}>
                <div className="mb-1 flex justify-between text-[13px]"><span className="text-ink-2">{DROP_LABELS[x.reason] ?? x.reason}</span><span className="num text-ink">{fmtNum(x.n)}</span></div>
                <Progress value={(x.n / dropMax) * 100} />
              </div>
            )) : <p className="text-[14px] text-ink-2">{d.data ? "No finished runs with drops in the last 30 days." : "—"}</p>}
          </CardContent>
        </Card>
        <Card>
          <CardHeader><div><CardTitle>Quality check</CardTitle><CardDescription>Every saved lead is checked after its run. Marked scrap teaches future runs to skip it.</CardDescription></div></CardHeader>
          <CardContent className="space-y-4" data-testid="insights-qa">
            {qa.data ? (
              <>
                <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                  {([["Passed", qa.data.leads.passed], ["Review", qa.data.leads.review], ["Scrap", qa.data.leads.scrap], ["Patterns learned", learned]] as const).map(([k, v]) => (
                    <div key={k} className="rounded-[12px] border border-hairline bg-surface px-3 py-2">
                      <div className="text-[12px] text-ink-3">{k}</div><div className="num text-[20px] font-semibold text-ink">{fmtNum(v)}</div>
                    </div>))}
                </div>
                <p className="text-[13px] text-ink-2"><span className="num">{fmtNum(qaChecked)}</span> of <span className="num">{fmtNum(qa.data.total)}</span> leads checked · scrap rate <span className="num">{(qa.data.scrap_rate * 100).toFixed(1)}%</span></p>
                {qaReasons.map((r) => (
                  <div key={`${r.status}:${r.reason}`}>
                    <div className="mb-1 flex justify-between text-[13px]"><span className="text-ink-2">{r.status === "scrap" ? "Scrap" : "Review"} · {r.reason.replace(/^manual:/, "marked ").replace(/_/g, " ")}</span><span className="num text-ink">{fmtNum(r.n)}</span></div>
                    <Progress value={(r.n / qaReasonMax) * 100} />
                  </div>))}
              </>
            ) : qa.error ? <p className="text-[14px] text-ink-2">Quality numbers are not available yet.</p> : <Skeleton className="h-32" />}
          </CardContent>
        </Card>
        <Card>
          <CardHeader><div><CardTitle>Industry benchmarks</CardTitle><CardDescription>Shown only when 5 or more workspaces contribute</CardDescription></div></CardHeader>
          <CardContent>
            {d.data?.benchmarks.length ? (
              <ul className="divide-y divide-[#E5E5EA]/70">{d.data.benchmarks.map((b) => (
                <li key={b.metric} className="flex justify-between py-3 text-[14px]"><span className="text-ink-2">{b.metric.replace(/_/g, " ")}</span>
                  <span className="num text-ink">{(b.value * 100).toFixed(1)}% <Badge tone="outline">k={b.k_tenants}</Badge></span></li>))}</ul>
            ) : <p className="text-[14px] text-ink-2">{d.data?.benchmark_note ?? "—"}</p>}
          </CardContent>
        </Card>
      </div>
    </>
  );
}
