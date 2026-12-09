"use client";
import { Bar, BarChart, CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api } from "@/lib/api";
import { useApi } from "@/lib/use-api";
import { PageHeader, ErrorNote } from "@/components/shell/page-header";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";

const AX = { fontSize: 11, fill: "#86868B" };
const TIP = { contentStyle: { borderRadius: 12, border: "1px solid #E5E5EA", fontSize: 12 } };

export default function InsightsPage() {
  const d = useApi(api.insights);
  const series = (d.data?.series ?? []).map((s) => ({ ...s, day: s.day.slice(5) }));
  const reasons = (d.data?.reasons ?? []).map((r) => ({ reason: (r.reason ?? "other").toLowerCase().replace(/_/g, " "), n: r.n }));
  return (
    <>
      <PageHeader title="Insights" subtitle="Your workspace, your industry, the platform" />
      <ErrorNote error={d.error} />
      <div className="grid gap-6 lg:grid-cols-2">
        <Card className="lg:col-span-2">
          <CardHeader><div><CardTitle>Delivered vs rejected</CardTitle><CardDescription>Last 30 days</CardDescription></div></CardHeader>
          <CardContent className="h-[260px]">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={series} margin={{ left: -20, right: 8 }}>
                <CartesianGrid stroke="#E5E5EA" vertical={false} /><XAxis dataKey="day" tick={AX} tickLine={false} axisLine={false} interval={6} />
                <YAxis tick={AX} tickLine={false} axisLine={false} allowDecimals={false} /><Tooltip {...TIP} />
                <Line type="monotone" dataKey="accepted" stroke="#0071E3" strokeWidth={2} dot={false} isAnimationActive={false} />
                <Line type="monotone" dataKey="rejected" stroke="#86868B" strokeWidth={1.5} dot={false} isAnimationActive={false} />
              </LineChart>
            </ResponsiveContainer>
          </CardContent>
        </Card>
        <Card>
          <CardHeader><div><CardTitle>Why items were skipped</CardTitle><CardDescription>Rejected items cost 0 credits</CardDescription></div></CardHeader>
          <CardContent className="h-[260px]">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={reasons} layout="vertical" margin={{ left: 40, right: 8 }}>
                <XAxis type="number" tick={AX} axisLine={false} tickLine={false} allowDecimals={false} />
                <YAxis type="category" dataKey="reason" tick={AX} axisLine={false} tickLine={false} width={110} /><Tooltip {...TIP} />
                <Bar dataKey="n" fill="#1D1D1F" fillOpacity={0.18} radius={[0, 6, 6, 0]} maxBarSize={22} isAnimationActive={false} />
              </BarChart>
            </ResponsiveContainer>
          </CardContent>
        </Card>
        <Card>
          <CardHeader><div><CardTitle>Industry benchmarks</CardTitle><CardDescription>Shown only when 5 or more workspaces contribute</CardDescription></div></CardHeader>
          <CardContent>
            {d.data?.benchmarks.length ? (
              <ul className="divide-y divide-hairline">{d.data.benchmarks.map((b) => (
                <li key={b.metric} className="flex justify-between py-3 text-[14px]"><span className="text-ink-2">{b.metric.replace(/_/g, " ")}</span>
                  <span className="num text-ink">{(b.value * 100).toFixed(1)}% <Badge tone="outline">k={b.k_tenants}</Badge></span></li>))}</ul>
            ) : <p className="text-[14px] text-ink-2">{d.data?.benchmark_note ?? "—"}</p>}
            <div className="mt-6 grid grid-cols-5 gap-2">{(d.data?.stages ?? []).map((s) => (
              <div key={s.stage} className="text-center"><div className="num text-[17px] font-semibold text-ink">{s.n}</div><div className="text-[11px] text-ink-3">{s.stage}</div></div>))}</div>
          </CardContent>
        </Card>
      </div>
    </>
  );
}
