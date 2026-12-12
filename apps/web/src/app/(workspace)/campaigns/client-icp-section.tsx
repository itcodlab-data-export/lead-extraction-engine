"use client";
import { useState } from "react";
import { type Client } from "@/lib/api";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input, Label } from "@/components/ui/input";
import { Segmented } from "@/components/ui/segmented";
import { Select } from "@/components/ui/select";
import { TagInput } from "@/components/ui/tag-input";

export interface IcpForm {
  clientId: string; clientName: string; clientOffering: string;
  segments: string[]; keywords: string[]; locations: string[]; leadCount: number;
  wantEmail: boolean; wantPhone: boolean; wantWebsite: boolean;
}
const TARGETS = ["25", "50", "100", "200", "500", "1000"] as const;
type TargetValue = (typeof TARGETS)[number];
export const emptyIcp = (): IcpForm => ({ clientId: "", clientName: "", clientOffering: "", segments: [], keywords: [],
  locations: [], leadCount: 100, wantEmail: true, wantPhone: false, wantWebsite: true });

export function icpPayload(f: IcpForm) {
  const fields = [f.wantEmail && "email", f.wantPhone && "phone", f.wantWebsite && "website"].filter(Boolean);
  return f.clientId
    ? { client_id: f.clientId, target_buyer_segments: f.segments, target_keywords: f.keywords, target_locations: f.locations,
        target_lead_count: f.leadCount, required_contact_fields: fields }
    : { client_name: f.clientName || undefined, client_offering: f.clientOffering || undefined, target_buyer_segments: f.segments,
        target_keywords: f.keywords, target_locations: f.locations, target_lead_count: f.leadCount, required_contact_fields: fields };
}

export function ClientIcpSection({ clients, f, setF }: { clients: Client[]; f: IcpForm; setF: (f: IcpForm) => void }) {
  const [adding, setAdding] = useState(clients.length === 0);
  const summary = [f.clientId ? clients.find((c) => c.id === f.clientId)?.name : f.clientName, f.segments.length ? `${f.segments.length} segment${f.segments.length > 1 ? "s" : ""}` : null,
    f.locations.length ? f.locations.join(", ") : null, f.leadCount ? `${f.leadCount} leads` : null].filter(Boolean);
  return (
    <div className="space-y-3 rounded-[16px] border border-hairline bg-canvas/60 p-4">
      <p className="text-[13px] font-semibold text-ink">Client &amp; Target ICP Allocation</p>
      <div>
        <Label>Client</Label>
        {adding || !clients.length ? (
          <div className="grid gap-2 sm:grid-cols-2">
            <Input placeholder="Client name" value={f.clientName} onChange={(e) => setF({ ...f, clientName: e.target.value, clientId: "" })} />
            <Input placeholder="What client sells / offering" value={f.clientOffering} onChange={(e) => setF({ ...f, clientOffering: e.target.value })} />
          </div>
        ) : (
          <div className="flex gap-2">
            <Select ariaLabel="Client" value={f.clientId} onValueChange={(v) => setF({ ...f, clientId: v, clientName: "" })}
              options={clients.map((c) => ({ value: c.id, label: c.name }))} placeholder="Choose an existing client" className="flex-1" />
            <Button type="button" variant="secondary" size="sm" onClick={() => setAdding(true)}>New client</Button>
          </div>
        )}
      </div>
      <div><Label>Who we are finding (buyer segments / decision makers)</Label>
        <TagInput value={f.segments} onChange={(v) => setF({ ...f, segments: v })} placeholder="e.g. Real Estate Builders, Corporate HR"
          suggestions={["Real Estate Builders & Developers", "Corporate Gifting / HR Buyers", "Preschools / Daycares", "Malls", "Hotels & Resorts", "Toy Wholesalers"]} />
      </div>
      <div><Label>Search keywords</Label><TagInput value={f.keywords} onChange={(v) => setF({ ...f, keywords: v })} placeholder="e.g. play-zone equipment" /></div>
      <div className="grid gap-3 sm:grid-cols-2">
        <div><Label>Target locations</Label><TagInput value={f.locations} onChange={(v) => setF({ ...f, locations: v })} placeholder="City, State or Country" /></div>
        <div><Label>Target leads</Label>
          <Segmented ariaLabel="Target leads" value={String(f.leadCount) as TargetValue} onChange={(v) => setF({ ...f, leadCount: Number(v) })}
            options={TARGETS.map((n) => ({ value: n, label: n }))} />
        </div>
      </div>
      <div>
        <Label>Required contact fields</Label>
        <div className="flex flex-wrap gap-2">
          {([["wantEmail", "Verified Email"], ["wantPhone", "Phone"], ["wantWebsite", "Website"]] as const).map(([k, label]) => (
            <Button key={k} type="button" size="sm" variant="secondary" aria-pressed={f[k]} onClick={() => setF({ ...f, [k]: !f[k] })}
              className={f[k] ? "border-primary bg-[#0071E3]/[0.06] text-[#0060C0]" : undefined}>{label}</Button>
          ))}
        </div>
      </div>
      {summary.length ? <div className="flex flex-wrap items-center gap-1.5 rounded-full bg-surface px-3 py-1.5 text-[12px] text-ink-2"><Badge tone="outline">Targeting</Badge>{summary.join(" · ")}</div> : null}
    </div>
  );
}
