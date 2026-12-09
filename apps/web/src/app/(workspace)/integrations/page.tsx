"use client";
import { useState } from "react";
import { Download, FileSpreadsheet, RefreshCw } from "lucide-react";
import { api, download } from "@/lib/api";
import { useApi } from "@/lib/use-api";
import { PageHeader, ErrorNote } from "@/components/shell/page-header";
import { useSession } from "@/components/shell/session";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { toast } from "@/components/ui/sonner";

const LABEL: Record<string, [string, string]> = {
  google_sheets: ["Google Sheets", "Batched, idempotent sync of delivered leads to your sheet."],
  meta_capi: ["Meta Conversions API", "Sends lead stage changes back to Meta. Only personal fields are SHA-256 hashed."],
  meta_lead_ads: ["Meta Lead Ads", "Receives your paid form leads. They stay private to your workspace."],
  whatsapp_cloud: ["WhatsApp Cloud API", "Official Cloud API with opt-in gate; wa.me links until connected."],
  mail_vault: ["Your mail server", "Bring your own mailbox. Secrets are encrypted and never shown again."],
};

export default function IntegrationsPage() {
  const me = useSession();
  const st = useApi(api.integrations);
  const [busy, setBusy] = useState<string | null>(null);
  const exp = async (kind: "csv" | "xlsx") => {
    setBusy(kind);
    try { download(await api.exportFile(kind), `leads.${kind}`); } catch { toast.error("Export failed"); } finally { setBusy(null); }
  };
  return (
    <>
      <PageHeader title="Integrations" subtitle="Sheets, Excel and Meta setup" />
      <ErrorNote error={st.error} />
      <div className="mb-6 grid gap-6 md:grid-cols-2">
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
            <Button disabled={me?.role === "MEMBER" || !st.data?.google_sheets?.configured}
              onClick={async () => { try { await api.syncSheets(); toast.success("Sync queued"); } catch { toast.error("Could not queue sync"); } }}>Sync now</Button>
          </CardContent>
        </Card>
      </div>
      <Card>
        <CardHeader><div><CardTitle>Connections</CardTitle><CardDescription>Live credentials are added by your administrator on the server. Values are never displayed.</CardDescription></div></CardHeader>
        <CardContent>
          <ul className="divide-y divide-hairline">
            {Object.entries(st.data ?? {}).map(([k, v]) => (
              <li key={k} className="flex flex-col gap-2 py-4 sm:flex-row sm:items-center sm:justify-between" data-testid="integration">
                <div className="min-w-0"><div className="text-[14px] font-medium text-ink">{LABEL[k]?.[0] ?? k}</div><div className="text-[13px] text-ink-2">{LABEL[k]?.[1]}</div></div>
                <Badge tone={v.configured ? "green" : "neutral"}>{v.configured ? "Connected" : `Needs ${v.missing.length} setting${v.missing.length > 1 ? "s" : ""}`}</Badge>
              </li>))}
          </ul>
        </CardContent>
      </Card>
    </>
  );
}
