"use client";
import { useState } from "react";
import { Trash2 } from "lucide-react";
import { api, ApiError } from "@/lib/api";
import { useApi } from "@/lib/use-api";
import { fmtDate } from "@/lib/utils";
import { PageHeader, ErrorNote } from "@/components/shell/page-header";
import { useSession } from "@/components/shell/session";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, Label } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { toast } from "@/components/ui/sonner";
import { SearchStatusBadge } from "@/components/ui/search-status-badge";

const CATS = [["SELF_DOMAIN", "Our own domain"], ["STAFF", "Staff"], ["CLIENT", "Existing client"], ["COMPETITOR", "Competitor"]];

export default function SettingsPage() {
  const me = useSession();
  const admin = me?.role !== "MEMBER";
  const bl = useApi(api.blocklist);
  const conns = useApi(api.connectors);
  const ov = useApi(api.overview);
  const [f, setF] = useState({ category: "COMPETITOR", kind: "DOMAIN", value: "" });
  const add = async () => {
    try { await api.block(f); setF({ ...f, value: "" }); toast.success("Added to blocklist"); bl.reload(); }
    catch (e) { toast.error(e instanceof ApiError && e.status === 422 ? "Enter a valid domain, email or +phone" : "Could not add"); }
  };
  return (
    <>
      <PageHeader title="Settings" subtitle="Sources, blocklist and contact rules" />
      <ErrorNote error={bl.error ?? conns.error} />
      <SearchStatusBadge ov={ov.data} />
      <Card className="mb-6">
        <CardHeader><div><CardTitle>Sources</CardTitle><CardDescription>Only enabled sources can be used in campaigns.</CardDescription></div></CardHeader>
        <CardContent className="grid gap-3 sm:grid-cols-2">
          {(conns.data ?? []).map((c) => (
            <div key={c.name} className="glass-tile flex items-center justify-between gap-3 p-4">
              <div className="min-w-0"><div className="text-[14px] font-medium capitalize text-ink">{c.name.replace(/_/g, " ")}</div>
                <div className="text-[12px] text-ink-3">{c.signal.replace(/_/g, " ")}{c.free ? " · ₹0, no key" : ""}{c.missing_credentials.length ? " · needs server credentials" : ""}</div></div>
              <Button size="sm" variant={c.enabled ? "secondary" : "primary"} disabled={!admin || c.missing_credentials.length > 0}
                onClick={async () => { await api.toggleConnector(c.name, !c.enabled); conns.reload(); }}>{c.enabled ? "Turn off" : "Turn on"}</Button>
            </div>))}
        </CardContent>
      </Card>
      <Card>
        <CardHeader><div><CardTitle>Blocklist</CardTitle><CardDescription>Never deliver your own team, clients or competitors. Emails and phones are stored only as keyed hashes.</CardDescription></div></CardHeader>
        <CardContent>
          {admin ? (
            <div className="mb-5 grid gap-3 md:grid-cols-[1fr_1fr_2fr_auto] md:items-end">
              <div><Label>Category</Label><Select ariaLabel="Category" value={f.category} onValueChange={(v) => setF({ ...f, category: v })} options={CATS.map(([value, label]) => ({ value, label }))} /></div>
              <div><Label>Type</Label><Select ariaLabel="Type" value={f.kind} onValueChange={(v) => setF({ ...f, kind: v })} options={[{ value: "DOMAIN", label: "Domain" }, { value: "EMAIL", label: "Email" }, { value: "PHONE", label: "Phone" }]} /></div>
              <div><Label htmlFor="bv">Value</Label><Input id="bv" value={f.value} onChange={(e) => setF({ ...f, value: e.target.value })} placeholder="competitor.com" /></div>
              <Button onClick={add} disabled={f.value.length < 3}>Add</Button>
            </div>) : null}
          <Table>
            <THead><TR><TH>Category</TH><TH>Type</TH><TH>Value</TH><TH>Added</TH><TH /></TR></THead>
            <TBody>
              {(bl.data ?? []).map((b) => (
                <TR key={b.id}><TD><Badge>{b.category.replace(/_/g, " ").toLowerCase()}</Badge></TD><TD className="text-ink-2">{b.match_type.replace("_HMAC", "").toLowerCase()}</TD>
                  <TD className="font-medium">{b.value}</TD><TD className="num text-[13px] text-ink-2">{fmtDate(b.created_at)}</TD>
                  <TD className="text-right">{admin ? <Button variant="ghost" size="icon" aria-label="Remove" onClick={async () => { await api.unblock(b.id); bl.reload(); }}><Trash2 strokeWidth={1.5} /></Button> : null}</TD></TR>))}
              {!bl.loading && !bl.data?.length ? <TR><TD colSpan={5} className="py-8 text-center text-ink-3">Nothing blocked yet.</TD></TR> : null}
            </TBody>
          </Table>
        </CardContent>
      </Card>
    </>
  );
}
