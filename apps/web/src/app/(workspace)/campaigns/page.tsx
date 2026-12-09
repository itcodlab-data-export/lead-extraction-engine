"use client";
import { useState } from "react";
import { api } from "@/lib/api";
import { useApi } from "@/lib/use-api";
import { fmtDate, fmtNum } from "@/lib/utils";
import { PageHeader, ErrorNote } from "@/components/shell/page-header";
import { useSession } from "@/components/shell/session";
import { Card } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { StatusPill } from "@/components/ui/status-pill";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { CampaignBuilder } from "./builder";
import { CampaignDetail } from "./detail";

export default function CampaignsPage() {
  const me = useSession();
  const list = useApi(api.campaigns);
  const conns = useApi(api.connectors);
  const ov = useApi(api.overview);
  const [open, setOpen] = useState(false);
  const [sel, setSel] = useState<string | null>(null);
  const canEdit = me?.role !== "MEMBER";
  return (
    <>
      <PageHeader title="Campaigns" subtitle="Live telemetry for every signal run"
        actions={canEdit ? <Button onClick={() => setOpen(true)}>New campaign</Button> : undefined} />
      <ErrorNote error={list.error} />
      <Card>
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
            {!list.loading && !list.data?.length ? <TR><TD colSpan={8} className="py-10 text-center text-ink-3">No campaigns yet.</TD></TR> : null}
          </TBody>
        </Table>
      </Card>
      <CampaignBuilder open={open} onOpenChange={setOpen} connectors={conns.data ?? []} industry={ov.data?.industry ?? null} onCreated={list.reload} />
      <CampaignDetail id={sel} onClose={() => setSel(null)} canEdit={canEdit} onChanged={list.reload} />
    </>
  );
}
