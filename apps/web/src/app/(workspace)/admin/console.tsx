"use client";
import { Copy } from "lucide-react";
import { api } from "@/lib/api";
import { useApi } from "@/lib/use-api";
import { fmtDate } from "@/lib/utils";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { ErrorNote } from "@/components/shell/page-header";
import { Stat } from "@/components/ui/stat";
import { toast } from "@/components/ui/sonner";

const tone = (s: string) => (s.startsWith("BUILT") ? "green" : s.startsWith("HITL") ? "amber" : "neutral") as "green" | "amber" | "neutral";

export function DevConsole() {
  const d = useApi(api.admin.console);
  const c = d.data;
  const copy = async (inc: unknown) => {
    const packet = JSON.stringify({ version: c?.version, migration: c?.migration_revision, incident: inc }, null, 2);
    try { await navigator.clipboard.writeText(packet); toast.success("Debug packet copied"); } catch { toast.error("Clipboard unavailable"); }
  };
  const built = c?.sig_register.filter((s) => s.status.startsWith("BUILT")).length ?? 0;
  return (
    <div className="space-y-6" data-testid="dev-console">
      <ErrorNote error={d.error} />
      <div className="grid gap-6 md:grid-cols-4">
        <Card><CardContent className="pt-6"><Stat label="Version" value={c?.version ?? "—"} /></CardContent></Card>
        <Card><CardContent className="pt-6"><Stat label="Migration" value={c?.migration_revision ?? "—"} /></CardContent></Card>
        <Card><CardContent className="pt-6"><Stat label="SIG built" value={c ? `${built}/${c.sig_register.length}` : "—"} /></CardContent></Card>
        <Card><CardContent className="pt-6"><Stat label="Backup" value={c ? (typeof c.backup?.created_at === "string" ? "OK" : "None") : "—"} hint={c ? `${String(c.backup?.status ?? c.backup?.created_at ?? "")} · rollback is read-only` : undefined} /></CardContent></Card>
      </div>
      <Card>
        <CardHeader><div><CardTitle>SIG-01 to SIG-40</CardTitle><CardDescription>From docs/signal/SIG_REGISTER.md</CardDescription></div></CardHeader>
        <CardContent><div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4">{c?.sig_register.map((s) => (
          <div key={s.id} className="rounded-[12px] border border-hairline p-3" title={s.requirement}>
            <div className="flex items-center justify-between gap-2"><span className="num text-[13px] font-semibold text-ink">{s.id}</span><Badge tone={tone(s.status)}>{s.status.split(" ")[0].toLowerCase()}</Badge></div>
            <div className="mt-1 line-clamp-2 text-[12px] text-ink-2">{s.requirement}</div></div>))}</div></CardContent>
      </Card>
      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader><div><CardTitle>Incidents</CardTitle><CardDescription>dev_incidents (newest first)</CardDescription></div></CardHeader>
          <CardContent>{c?.incidents.length ? (
            <ul className="divide-y divide-hairline">{c.incidents.map((i) => (
              <li key={i.id} className="flex items-center justify-between gap-3 py-3"><div className="min-w-0"><div className="text-[14px] text-ink">{i.code}</div>
                <div className="truncate text-[12px] text-ink-3">{i.message} · {fmtDate(i.created_at)}</div></div>
                <Button size="sm" variant="secondary" onClick={() => copy(i)}><Copy strokeWidth={1.5} />Copy debug packet</Button></li>))}</ul>
          ) : <p className="text-[14px] text-ink-3">No incidents recorded.</p>}</CardContent>
        </Card>
        <Card>
          <CardHeader><div><CardTitle>Lessons</CardTitle><CardDescription>docs/signal/lessons</CardDescription></div></CardHeader>
          <CardContent><ul className="space-y-2">{c?.lessons.map((l) => <li key={l.id} className="text-[14px] text-ink"><span className="num mr-2 text-ink-3">{l.id}</span>{l.title.replace(/^L-\d+\s*/, "")}</li>)}</ul></CardContent>
        </Card>
      </div>
      <Card>
        <CardHeader><div><CardTitle>Changelog</CardTitle><CardDescription>Latest entries</CardDescription></div></CardHeader>
        <CardContent><pre className="num max-h-[320px] overflow-auto whitespace-pre-wrap break-words rounded-[12px] bg-canvas p-4 text-[12px] leading-relaxed text-ink-2">{c?.changelog_tail.join("\n")}</pre></CardContent>
      </Card>
    </div>
  );
}
