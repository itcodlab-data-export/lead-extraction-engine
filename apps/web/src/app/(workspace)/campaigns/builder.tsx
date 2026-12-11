"use client";
import { useState } from "react";
import { api, ApiError, type Connector } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent } from "@/components/ui/dialog";
import { Input, Label } from "@/components/ui/input";
import { Segmented } from "@/components/ui/segmented";
import { Select } from "@/components/ui/select";
import { toast } from "@/components/ui/sonner";
import { cn } from "@/lib/utils";
import { useApi } from "@/lib/use-api";
import { ClientIcpSection, emptyIcp, icpPayload, type IcpForm } from "./client-icp-section";

const COUNTRIES = [{ value: "ANY", label: "Any country" }, { value: "US", label: "United States" }, { value: "IN", label: "India" }];

export function CampaignBuilder({ open, onOpenChange, connectors, industry, onCreated }: {
  open: boolean; onOpenChange: (v: boolean) => void; connectors: Connector[]; industry: string | null; onCreated: () => void;
}) {
  const [f, setF] = useState({ name: "", credits: 50, mode: "B2B" as "B2B" | "B2C", country: "ANY", state: "", city: "", age: 30, picks: [] as string[] });
  const [icp, setIcp] = useState<IcpForm>(emptyIcp());
  const clients = useApi(api.clients);
  const [problems, setProblems] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const toggle = (n: string) => setF({ ...f, picks: f.picks.includes(n) ? f.picks.filter((x) => x !== n) : [...f.picks, n] });
  const submit = async () => {
    setBusy(true); setProblems([]);
    try {
      await api.createCampaign({ name: f.name, connectors: f.picks, credits: f.credits, campaign_mode: f.mode,
        country_code: f.country === "ANY" ? null : f.country, state_slug: f.state || null, city_slug: f.city || null, max_signal_age_days: f.age,
        ...icpPayload(icp) },
        `ui-${crypto.randomUUID()}`);
      toast.success("Campaign queued"); onOpenChange(false); onCreated(); clients.reload();
    } catch (e) {
      const d = e instanceof ApiError ? (e.detail as { preflight?: string[] }) : null;
      setProblems(d?.preflight ?? [e instanceof Error ? e.message : "Could not create campaign"]);
    } finally { setBusy(false); }
  };
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent title="New campaign" description="Pre-flight checks credits, quotas and sources before anything is reserved." className="max-w-[560px]">
        <div className="space-y-4">
          <ClientIcpSection clients={clients.data ?? []} f={icp} setF={setIcp} />
          <div><Label htmlFor="cname">Name</Label><Input id="cname" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} placeholder="Q1 performance marketers" /></div>
          <div className="grid grid-cols-2 gap-3">
            <div><Label>Industry cluster</Label><div className="flex h-10 items-center rounded-[12px] border border-hairline bg-canvas px-3 text-[14px] text-ink-2">{industry?.replace(/_/g, " ") ?? "—"}</div></div>
            <div><Label htmlFor="credits">Credits to reserve</Label><Input id="credits" type="number" min={1} className="num" value={f.credits} onChange={(e) => setF({ ...f, credits: Number(e.target.value) })} /></div>
          </div>
          <div><Label>Audience</Label><Segmented ariaLabel="Campaign mode" value={f.mode} onChange={(v) => { setF({ ...f, mode: v }); if (v === "B2C") setIcp({ ...icp, wantEmail: false, wantPhone: false, wantWebsite: false }); }} options={[{ value: "B2B", label: "B2B" }, { value: "B2C", label: "B2C" }]} />
            {f.mode === "B2C" ? <p className="mt-1 text-[12px] text-ink-3">Public buyer-intent threads carry no email or phone — outreach is a reply on the public post.</p> : null}
          </div>
          <div className="grid gap-3 sm:grid-cols-3">
            <div><Label>Country</Label><Select ariaLabel="Country" value={f.country} onValueChange={(v) => setF({ ...f, country: v })} options={COUNTRIES} /></div>
            <div><Label htmlFor="st">State</Label><Input id="st" value={f.state} onChange={(e) => setF({ ...f, state: e.target.value })} placeholder="optional" /></div>
            <div><Label htmlFor="city">City</Label><Input id="city" value={f.city} onChange={(e) => setF({ ...f, city: e.target.value })} placeholder="optional" /></div>
          </div>
          <div><Label htmlFor="age">Signal freshness (days)</Label><Input id="age" type="number" min={1} max={365} className="num" value={f.age} onChange={(e) => setF({ ...f, age: Number(e.target.value) })} /></div>
          <div>
            <Label>Sources</Label>
            <div className="flex flex-wrap gap-2">
              {connectors.map((c) => {
                const usable = c.enabled && c.missing_credentials.length === 0;
                return (
                  <Button key={c.name} type="button" size="sm" variant="secondary" disabled={!usable} aria-pressed={f.picks.includes(c.name)} onClick={() => toggle(c.name)}
                    className={cn(f.picks.includes(c.name) && "border-primary bg-[#0071E3]/[0.06] text-[#0060C0]")}>{c.name.replace(/_/g, " ")}{c.free ? " · ₹0" : ""}</Button>
                );
              })}
            </div>
            <p className="mt-2 text-[12px] text-ink-3">Turn sources on in Settings. Sources needing credentials stay off until they are added.</p>
          </div>
          {problems.length ? <ul role="alert" className="space-y-1 rounded-[12px] bg-[#FF3B30]/[0.06] px-4 py-3 text-[13px] text-[#C4251C]">{problems.map((p) => <li key={p}>{p}</li>)}</ul> : null}
          <div className="flex justify-end gap-2 pt-2">
            <Button variant="secondary" onClick={() => onOpenChange(false)}>Cancel</Button>
            <Button onClick={submit} disabled={busy || !f.name || f.picks.length === 0}>{busy ? "Checking…" : "Run pre-flight & queue"}</Button>
          </div>
        </div>
      </DialogContent>
    </Dialog>
  );
}
