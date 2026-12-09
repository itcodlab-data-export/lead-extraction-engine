"use client";
import { useState } from "react";
import { api, type TenantRow } from "@/lib/api";
import { useApi } from "@/lib/use-api";
import { fmtNum } from "@/lib/utils";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Dialog, DialogContent } from "@/components/ui/dialog";
import { Input, Label } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { toast } from "@/components/ui/sonner";

export function TenantsPanel() {
  const t = useApi(api.admin.tenants);
  const inds = useApi(api.industries);
  const [grant, setGrant] = useState<TenantRow | null>(null);
  const [edit, setEdit] = useState<TenantRow | null>(null);
  const [create, setCreate] = useState(false);
  const [g, setG] = useState({ amount: 100, reason: "manual top-up" });
  const [q, setQ] = useState({ industry: "", daily_lock_quota: 0, daily_credit_cap: 0, max_concurrent_campaigns: 0 });
  const [n, setN] = useState({ name: "", industry_slug: "saas_b2b", admin_login: "", admin_password: "", credits: 0 });
  const indOpts = (inds.data ?? []).map((i) => ({ value: i.slug, label: i.name }));
  const run = async (fn: () => Promise<unknown>, ok: string) => { try { await fn(); toast.success(ok); t.reload(); return true; } catch { toast.error("Action failed"); return false; } };
  return (
    <>
      <div className="mb-4 flex justify-end"><Button onClick={() => setCreate(true)}>New workspace</Button></div>
      <Card>
        <Table>
          <THead><TR><TH>Workspace</TH><TH>Industry cluster</TH><TH>Tier</TH><TH className="text-right">Credit cap/day</TH><TH className="text-right">Lock quota/day</TH><TH /></TR></THead>
          <TBody>{(t.data ?? []).map((r) => (
            <TR key={r.id} data-testid="tenant-row"><TD className="font-medium">{r.name}</TD><TD><Badge tone="blue">{r.industry.replace(/_/g, " ")}</Badge></TD>
              <TD className="text-ink-2">{r.tier?.toLowerCase()}</TD><TD className="num text-right">{fmtNum(r.daily_credit_cap)}</TD><TD className="num text-right">{fmtNum(r.daily_lock_quota)}</TD>
              <TD className="whitespace-nowrap text-right"><Button size="sm" variant="secondary" onClick={() => setGrant(r)}>Grant credits</Button>{" "}
                <Button size="sm" variant="ghost" onClick={() => { setEdit(r); setQ({ industry: r.industry, daily_lock_quota: r.daily_lock_quota, daily_credit_cap: r.daily_credit_cap, max_concurrent_campaigns: r.max_concurrent_campaigns }); }}>Edit</Button></TD></TR>))}
          </TBody>
        </Table>
      </Card>
      <Dialog open={!!grant} onOpenChange={(v) => !v && setGrant(null)}>
        <DialogContent title="Grant credits" description={grant ? `Adds credits to ${grant.name}. Written to the audit log.` : ""}>
          <div className="space-y-4">
            <div><Label htmlFor="amt">Amount</Label><Input id="amt" type="number" className="num" min={1} value={g.amount} onChange={(e) => setG({ ...g, amount: Number(e.target.value) })} /></div>
            <div><Label htmlFor="why">Reason</Label><Input id="why" value={g.reason} onChange={(e) => setG({ ...g, reason: e.target.value })} /></div>
            <div className="flex justify-end"><Button onClick={async () => { if (grant && await run(() => api.admin.grant(grant.id, g.amount, g.reason), "Credits granted")) setGrant(null); }}>Grant</Button></div>
          </div>
        </DialogContent>
      </Dialog>
      <Dialog open={!!edit} onOpenChange={(v) => !v && setEdit(null)}>
        <DialogContent title="Workspace controls" description="Industry cluster is admin-locked: workspaces cannot change it themselves.">
          <div className="space-y-4">
            <div><Label>Industry cluster</Label><Select ariaLabel="Industry cluster" value={q.industry} onValueChange={(v) => setQ({ ...q, industry: v })} options={indOpts} /></div>
            <div className="grid grid-cols-3 gap-3">
              <div><Label htmlFor="cap">Credit cap</Label><Input id="cap" type="number" className="num" value={q.daily_credit_cap} onChange={(e) => setQ({ ...q, daily_credit_cap: Number(e.target.value) })} /></div>
              <div><Label htmlFor="lq">Lock quota</Label><Input id="lq" type="number" className="num" value={q.daily_lock_quota} onChange={(e) => setQ({ ...q, daily_lock_quota: Number(e.target.value) })} /></div>
              <div><Label htmlFor="mc">Campaigns</Label><Input id="mc" type="number" className="num" value={q.max_concurrent_campaigns} onChange={(e) => setQ({ ...q, max_concurrent_campaigns: Number(e.target.value) })} /></div>
            </div>
            <div className="flex justify-end"><Button onClick={async () => {
              if (!edit) return;
              const ok = await run(async () => { await api.admin.industry(edit.id, q.industry);
                await api.admin.quotas(edit.id, { daily_credit_cap: q.daily_credit_cap, daily_lock_quota: q.daily_lock_quota, max_concurrent_campaigns: q.max_concurrent_campaigns }); }, "Saved");
              if (ok) setEdit(null); }}>Save</Button></div>
          </div>
        </DialogContent>
      </Dialog>
      <Dialog open={create} onOpenChange={setCreate}>
        <DialogContent title="New workspace" description="Creates the workspace, its quotas and its first administrator.">
          <div className="space-y-4">
            <div><Label htmlFor="nn">Name</Label><Input id="nn" value={n.name} onChange={(e) => setN({ ...n, name: e.target.value })} /></div>
            <div><Label>Industry cluster</Label><Select ariaLabel="New industry" value={n.industry_slug} onValueChange={(v) => setN({ ...n, industry_slug: v })} options={indOpts} /></div>
            <div className="grid grid-cols-2 gap-3">
              <div><Label htmlFor="al">Admin login</Label><Input id="al" value={n.admin_login} onChange={(e) => setN({ ...n, admin_login: e.target.value })} /></div>
              <div><Label htmlFor="ap">Admin password</Label><Input id="ap" type="password" value={n.admin_password} onChange={(e) => setN({ ...n, admin_password: e.target.value })} /></div>
            </div>
            <div><Label htmlFor="nc">Starting credits</Label><Input id="nc" type="number" className="num" value={n.credits} onChange={(e) => setN({ ...n, credits: Number(e.target.value) })} /></div>
            <div className="flex justify-end"><Button disabled={!n.name || n.admin_password.length < 12} onClick={async () => { if (await run(() => api.admin.createTenant(n), "Workspace created")) setCreate(false); }}>Create</Button></div>
          </div>
        </DialogContent>
      </Dialog>
    </>
  );
}
