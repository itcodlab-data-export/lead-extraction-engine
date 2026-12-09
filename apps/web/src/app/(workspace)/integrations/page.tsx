"use client";
import { useState } from "react";
import { Download, FileSpreadsheet, RefreshCw } from "lucide-react";
import { api, download } from "@/lib/api";
import { useApi } from "@/lib/use-api";
import { fmtRelative } from "@/lib/utils";
import { PageHeader, ErrorNote } from "@/components/shell/page-header";
import { useSession } from "@/components/shell/session";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { CompactStatusRow } from "@/components/ui/compact-status-row";
import { GlassEmptyState } from "@/components/ui/glass-empty-state";
import { toast } from "@/components/ui/sonner";

const LABEL: Record<string, [string, string]> = {
  google_sheets: ["Google Sheets", "Batched, idempotent sync of delivered leads to your sheet."],
  meta_capi: ["Meta Conversions API", "Sends lead stage changes back to Meta. Only personal fields are SHA-256 hashed."],
  meta_lead_ads: ["Meta Lead Ads", "Receives your paid form leads. They stay private to your workspace."],
  whatsapp_cloud: ["WhatsApp Cloud API", "Official Cloud API with opt-in gate; wa.me links until connected."],
  mail_vault: ["Your mail server", "Bring your own mailbox. Secrets are encrypted and never shown again."],
};

interface SyncRow { at: string; queued: number }

export default function IntegrationsPage() {
  const me = useSession();
  const st = useApi(api.integrations);
  const [busy, setBusy] = useState<string | null>(null);
  const [syncs, setSyncs] = useState<SyncRow[]>([]);
  const exp = async (kind: "csv" | "xlsx") => {
    setBusy(kind);
    try { download(await api.exportFile(kind), `leads.${kind}`); } catch { toast.error("Export failed"); } finally { setBusy(null); }
  };
  const syncNow = async () => {
    setBusy("sync");
    try { const r = await api.syncSheets(); setSyncs((s) => [{ at: new Date().toISOString(), queued: r.queued }, ...s].slice(0, 5)); toast.success("Sync queued"); }
    catch { toast.error("Could not queue sync"); } finally { setBusy(null); }
  };
  return (
    <>
      <PageHeader title="Integrations" subtitle="Sheets, Excel and Meta setup" />
      <ErrorNote error={st.error} />
      <div className="mb-5 grid gap-5 md:grid-cols-2">
        <Card>
          <CardHeader><div><CardTitle>Export</CardTitle><CardDescription>Download every lead in your workspace.</CardDescription></div><FileSpreadsheet className="text-ink-3" strokeWidth={1.5} /></CardHeader>
          <CardContent className="flex flex-wrap gap-2">
            <Button variant="secondary" onClick={() => exp("csv")} disabled={busy !== null}><Download strokeWidth={1.5} />CSV</Button>
            <Button variant="secondary" onClick={() => exp("xlsx")} disabled={busy !== null}><Download strokeWidth={1.5} />Excel</Button>
          </CardContent>
        </Card>
        <Card>
          <CardHeader><div><CardTitle>Sync to Google Sheets</CardTitle><CardDescription>Queues a sync job; rate limits are retried automatically.</CardDescription></div><RefreshCw className="text-ink-3" strokeWidth={1.5} /></CardHeader>
          <CardContent>
            <Button disabled={me?.role === "MEMBER" || !st.data?.google_sheets?.configured || busy !== null} onClick={syncNow}>Sync now</Button>
            {!st.data?.google_sheets?.configured && st.data?.google_sheets ? (
              <p className="mt-3 text-[12px] text-ink-3">Needs server setting{st.data.google_sheets.missing.length > 1 ? "s" : ""}: {st.data.google_sheets.missing.map((m) => <Badge key={m} tone="outline" className="ml-1">{m}</Badge>)}</p>
            ) : null}
          </CardContent>
        </Card>
      </div>
      <Card className="mb-5">
        <CardHeader><div><CardTitle>Connections</CardTitle><CardDescription>Live credentials are added by your administrator on the server. Values are never displayed.</CardDescription></div></CardHeader>
        <CardContent className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {Object.entries(st.data ?? {}).map(([k, v]) => (
            <div key={k} className="glass-tile flex flex-col gap-2 p-4" data-testid="integration">
              <div className="flex items-start justify-between gap-2">
                <div className="min-w-0"><div className="text-[14px] font-medium text-ink">{LABEL[k]?.[0] ?? k}</div></div>
                <Badge tone={v.configured ? "green" : "neutral"}>{v.configured ? "Connected" : `Needs ${v.missing.length} setting${v.missing.length > 1 ? "s" : ""}`}</Badge>
              </div>
              <p className="text-[12px] text-ink-2">{LABEL[k]?.[1]}</p>
            </div>
          ))}
        </CardContent>
      </Card>
      <Card>
        <CardHeader><div><CardTitle>Recent syncs</CardTitle><CardDescription>This session&apos;s queued sync jobs</CardDescription></div></CardHeader>
        <CardContent className="flex flex-col gap-1">
          {syncs.length ? syncs.map((s, i) => (
            <CompactStatusRow key={i} icon={RefreshCw} title="Sheets sync queued" meta={`${s.queued} job${s.queued === 1 ? "" : "s"}`} health={100} timestamp={fmtRelative(s.at)} />
          )) : <GlassEmptyState icon={RefreshCw} title="No syncs yet this session" hint="Click Sync now once Google Sheets is connected." />}
        </CardContent>
      </Card>
    </>
  );
}
