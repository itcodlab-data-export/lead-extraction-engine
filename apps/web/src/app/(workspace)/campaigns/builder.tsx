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

type Mode = "B2B" | "B2C" | "HYBRID";
const MODES: { value: Mode; label: string }[] = [{ value: "B2B", label: "B2B" }, { value: "B2C", label: "B2C" }, { value: "HYBRID", label: "Hybrid" }];
const WAVES = [{ value: "4", label: "4 waves (recommended)" }, { value: "3", label: "3 waves" }, { value: "2", label: "2 waves" }, { value: "1", label: "1 wave" }];
const MODE_HINT: Record<Mode, string> = {
  B2B: "Businesses with a website, a mail-ready email or a phone.",
  B2C: "Real buyers only: their own public posts and comments. Outreach is a reply on that post; a contact is kept only if the buyer shared it there.",
  HYBRID: "Runs business and public-buyer sources together. Each lead keeps the rules of its own kind.",
};
const COUNTRIES = [{ value: "ANY", label: "Any country" }, { value: "US", label: "United States" }, { value: "IN", label: "India" }];

export function CampaignBuilder({ open, onOpenChange, connectors, industry, onCreated }: {
  open: boolean; onOpenChange: (v: boolean) => void; connectors: Connector[]; industry: string | null; onCreated: () => void;
}) {
  const [f, setF] = useState({ name: "", credits: 100, mode: "B2B" as Mode, waves: "4", country: "ANY", state: "", city: "", age: 30, picks: [] as string[] });
  const [icp, setIcp] = useState<IcpForm>(emptyIcp());
  const clients = useApi(api.clients);
  const packs = useApi(api.packs);
  const [pack, setPack] = useState({ pack: "NONE", sub: "", urls: "" });
  const packDef = packs.data?.packs.find((p) => p.pack === pack.pack);
  const choosePack = (v: string) => {
    const def = packs.data?.packs.find((p) => p.pack === v);
    const sub = def?.sub_niches[0];
    setPack({ ...pack, pack: v, sub: sub?.key ?? "" });
    if (def) setF({ ...f, country: def.country, mode: sub?.mode ?? f.mode });
    if (sub?.mode === "B2C") setIcp({ ...icp, wantEmail: false, wantPhone: false, wantWebsite: false });
  };
  const chooseSub = (v: string) => {
    setPack({ ...pack, sub: v });
    const m = packDef?.sub_niches.find((x) => x.key === v)?.mode;
    if (m) setF({ ...f, mode: m });
    if (m === "B2C") setIcp({ ...icp, wantEmail: false, wantPhone: false, wantWebsite: false });
  };
  const containerUrls = pack.urls.split(/\s+/).map((u) => u.trim()).filter(Boolean);
  const [problems, setProblems] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const toggle = (n: string) => setF({ ...f, picks: f.picks.includes(n) ? f.picks.filter((x) => x !== n) : [...f.picks, n] });
  const submit = async () => {
    setBusy(true); setProblems([]);
    try {
      await api.createCampaign({ name: f.name, connectors: f.picks, credits: f.credits, campaign_mode: f.mode, max_waves: Number(f.waves),
        country_code: f.country === "ANY" ? null : f.country, state_slug: f.state || null, city_slug: f.city || null, max_signal_age_days: f.age,
        ...icpPayload(icp),
        ...(packDef ? { industry_pack: packDef.pack, sub_niche: pack.sub || undefined } : {}),
        ...(containerUrls.length ? { container_urls: containerUrls.slice(0, 20) } : {}) },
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
          <div className="grid gap-3 sm:grid-cols-2" data-testid="industry-pack">
            <div><Label>Industry pack</Label><Select ariaLabel="Industry pack" value={pack.pack} onValueChange={choosePack}
              options={[{ value: "NONE", label: "No pack" }, ...(packs.data?.packs ?? []).map((p) => ({ value: p.pack, label: p.label }))]} /></div>
            <div><Label>Sub-niche</Label>{packDef ? <Select ariaLabel="Sub-niche" value={pack.sub} onValueChange={chooseSub}
              options={packDef.sub_niches.map((x) => ({ value: x.key, label: `${x.label} · ${x.mode}` }))} />
              : <div className="flex h-10 items-center rounded-[12px] border border-hairline bg-canvas px-3 text-[14px] text-ink-3">Pick a pack first</div>}</div>
          </div>
          {f.mode !== "B2B" ? (
            <div><Label htmlFor="containers">Known buyer places (optional)</Label>
              <textarea id="containers" rows={3} value={pack.urls} onChange={(e) => setPack({ ...pack, urls: e.target.value })}
                placeholder="One public link per line: a YouTube video, a Reddit thread or a t.me channel"
                className="glass-tile w-full resize-y px-3 py-2 text-[14px] text-ink placeholder:text-ink-3 focus:border-primary focus:outline-none focus:ring-4 focus:ring-[#0071E3]/10" />
              <p className="mt-1 text-[12px] text-ink-3"><span className="num">{Math.min(containerUrls.length, 20)}</span> of 20 links. Read first, through the same buyer filter as everything else.</p>
            </div>
          ) : null}
          <div><Label htmlFor="cname">Name</Label><Input id="cname" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} placeholder="Q1 performance marketers" /></div>
          <div className="grid grid-cols-2 gap-3">
            <div><Label>Industry cluster</Label><div className="flex h-10 items-center rounded-[12px] border border-hairline bg-canvas px-3 text-[14px] text-ink-2">{industry?.replace(/_/g, " ") ?? "—"}</div></div>
            <div><Label htmlFor="credits">Credits to reserve</Label><Input id="credits" type="number" min={1} className="num" value={f.credits} onChange={(e) => setF({ ...f, credits: Number(e.target.value) })} /></div>
          </div>
          <div className="grid gap-3 sm:grid-cols-[auto_1fr]">
            <div><Label>Audience</Label><Segmented ariaLabel="Campaign mode" value={f.mode} onChange={(v) => { setF({ ...f, mode: v }); if (v !== "B2B") setIcp({ ...icp, wantEmail: false, wantPhone: false, wantWebsite: false }); }} options={MODES} /></div>
            <div><Label>Search depth</Label><Select ariaLabel="Search depth" value={f.waves} onValueChange={(v) => setF({ ...f, waves: v })} options={WAVES} /></div>
          </div>
          <p className="-mt-2 text-[12px] text-ink-3" data-testid="mode-hint">{MODE_HINT[f.mode]} Waves: precise brief, wider areas, free sources, final sweep. Stops at the target.</p>
          <div className="grid gap-3 sm:grid-cols-3">
            <div><Label>Country</Label><Select ariaLabel="Country" value={f.country} onValueChange={(v) => setF({ ...f, country: v })} options={COUNTRIES} /></div>
            <div><Label htmlFor="st">State</Label><Input id="st" value={f.state} onChange={(e) => setF({ ...f, state: e.target.value })} placeholder="optional" /></div>
            <div><Label htmlFor="city">City</Label><Input id="city" value={f.city} onChange={(e) => setF({ ...f, city: e.target.value })} placeholder="optional" /></div>
          </div>
          {f.credits < icp.leadCount ? <p className="-mt-2 text-[12px] text-[#9A5B00]" data-testid="credit-cap">{f.credits} credits reserved, so at most {f.credits} of the {icp.leadCount} target leads can be saved.</p> : null}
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
