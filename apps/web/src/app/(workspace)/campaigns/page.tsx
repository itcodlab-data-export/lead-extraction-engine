"use client";
import { useState } from "react";
import { Megaphone } from "lucide-react";
import { api } from "@/lib/api";
import { useApi } from "@/lib/use-api";
import { fmtDate, fmtNum } from "@/lib/utils";
import { PageHeader, ErrorNote } from "@/components/shell/page-header";
import { useSession } from "@/components/shell/session";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { StatusPill } from "@/components/ui/status-pill";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { Stat } from "@/components/ui/stat";
import { GlassEmptyState } from "@/components/ui/glass-empty-state";
import { SearchStatusBadge } from "@/components/ui/search-status-badge";
import { CampaignBuilder } from "./builder";
import { CampaignDetail } from "./detail";
import { LiveRunner } from "./live-runner";

const RUNNING = new Set(["VALIDATING", "RESERVED", "RUNNING", "FINALIZING", "PAUSE_REQUESTED", "PAUSED"]);
const DONE = new Set(["SUCCEEDED", "PARTIAL_SUCCESS"]);

export default function CampaignsPage() {
  const me = useSession();
  const list = useApi(api.campaigns);
  const conns = useApi(api.connectors);
  const ov = useApi(api.overview);
  const [open, setOpen] = useState(false);
  const [sel, setSel] = useState<string | null>(null);
  const canEdit = me?.role !== "MEMBER";
  const rows = list.data ?? [];
  const queued = rows.filter((c) => c.state === "CREATED" || c.state === "QUEUED").length;
  const active = rows.filter((c) => RUNNING.has(c.state)).length;
  const done = rows.filter((c) => DONE.has(c.state)).length;
  const focus = rows.find((c) => RUNNING.has(c.state) || c.state === "QUEUED" || c.state === "CREATED") ?? rows[0];
  return (
    <>
      <PageHeader title="Campaigns" subtitle="Live telemetry for every signal run"
        actions={canEdit ? <Button onClick={() => setOpen(true)}>New campaign</Button> : undefined} />
      <ErrorNote error={list.error} />
      <SearchStatusBadge ov={ov.data} />
      <Card className="mb-5">
        <CardContent className="grid grid-cols-2 gap-6 pt-6 sm:grid-cols-4">
          <Stat label="Total" value={fmtNum(rows.length)} />
          <Stat label="Queued" value={fmtNum(queued)} />
          <Stat label="Active" value={fmtNum(active)} />
          <Stat label="Completed" value={fmtNum(done)} />
        </CardContent>
      </Card>
      <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_340px]">
      <Card className="min-w-0 overflow-x-auto">
        <Table>
          <THead><TR><TH>Name</TH><TH>State</TH><TH>Mode</TH><TH className="text-right">Accepted</TH><TH className="text-right">Rejected</TH><TH className="text-right">DLQ</TH><TH>Sources</TH><TH>Created</TH></TR></THead>
          <TBody>
            {(list.data ?? []).map((c) => (
              <TR key={c.id} className="cursor-pointer hover:bg-canvas" onClick={() => setSel(c.id)} data-testid="campaign-row">
                <TD className="font-medium">{c.name}</TD><TD><StatusPill state={c.state} /></TD><TD><Badge tone="outline">{c.campaign_mode}</Badge></TD>
                <TD className="num text-right">{fmtNum(c.accepted)}</TD><TD className="num text-right">{fmtNum(c.rejected)}</TD><TD className="num text-right">{fmtNum(c.dlq)}</TD>
                <TD><div className="flex gap-1">{(c.recipe.connectors ?? []).slice(0, 3).map((n) => <Badge key={n} tone="blue">{n.replace(/_/g, " ")}</Badge>)}</div></TD>
                <TD className="num whitespace-nowrap text-[13px] text-ink-2">{fmtDate(c.created_at)}</TD>
              </TR>
            ))}
            {!list.loading && !list.data?.length ? <TR><TD colSpan={8} className="p-0"><GlassEmptyState icon={Megaphone} title="No campaigns yet" hint="Create your first campaign to start a signal run." ctaLabel={canEdit ? undefined : "Open Settings"} ctaHref={canEdit ? undefined : "/settings"} /></TD></TR> : null}
          </TBody>
        </Table>
      </Card>
      <LiveRunner run={focus} onFinished={list.reload} />
      </div>
      <CampaignBuilder open={open} onOpenChange={setOpen} connectors={conns.data ?? []} industry={ov.data?.industry ?? null} onCreated={list.reload} />
      <CampaignDetail id={sel} onClose={() => setSel(null)} canEdit={canEdit} onChanged={list.reload} />
    </>
  );
}
