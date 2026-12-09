"use client";
import { useEffect, useState } from "react";
import { api, type Lead, type Stage } from "@/lib/api";
import { daysLeft, fmtDate } from "@/lib/utils";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent } from "@/components/ui/dialog";
import { Input, Label } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { Sheet, SheetContent } from "@/components/ui/sheet";
import { Stars } from "@/components/ui/stars";
import { toast } from "@/components/ui/sonner";

export const STAGES: Stage[] = ["New", "Contacted", "Qualified", "Won", "Lost"];
const REACTIONS = ["interested", "call back", "not now", "wrong person"];
const ORIGIN: Record<string, "blue" | "amber" | "neutral"> = { PUBLIC_SIGNAL: "blue", PRIVATE_PAID_AD: "amber", PRIVATE_UPLOAD: "neutral", PRIVATE_CRM: "neutral" };

function Row({ k, v }: { k: string; v: React.ReactNode }) {
  return <div className="flex items-start justify-between gap-4 py-2 text-[14px]"><span className="text-ink-3">{k}</span><span className="min-w-0 break-all text-right text-ink">{v || "—"}</span></div>;
}

export function LeadSheet({ id, onClose, onChanged, isAdmin }: { id: string | null; onClose: () => void; onChanged: () => void; isAdmin: boolean }) {
  return (
    <Sheet open={!!id} onOpenChange={(v) => !v && onClose()}>
      {id ? <Body key={id} id={id} onClose={onClose} onChanged={onChanged} isAdmin={isAdmin} /> : null}
    </Sheet>
  );
}

function Body({ id, onClose, onChanged, isAdmin }: { id: string; onClose: () => void; onChanged: () => void; isAdmin: boolean }) {
  const [l, setL] = useState<Lead | null>(null);
  const [confirm, setConfirm] = useState(false);
  const [days, setDays] = useState(120);
  useEffect(() => { api.lead(id).then(setL).catch(() => toast.error("Could not load lead")); }, [id]);
  const patch = async (v: Parameters<typeof api.patchLead>[1]) => {
    try {
      const r = await api.patchLead(id, v); setL(await api.lead(id)); onChanged();
      if (v.crm_stage === "Won") {
        if (r.won_shield === "OK") toast.success(`Won shield active for ${v.won_shield_days} days`);
        else toast.message(`Won saved · shield: ${r.won_shield?.toLowerCase().replace(/_/g, " ")}`);
      }
    } catch { toast.error("Update failed"); }
  };
  const lockDays = daysLeft(l?.lock?.locked_until), idleDays = daysLeft(l?.lock?.idle_release_at), shieldDays = daysLeft(l?.lock?.won_shield_until);
  return (
      <SheetContent title={l?.full_name ?? "Lead"}>
        {l ? (
          <div className="space-y-6">
            <div className="flex flex-wrap gap-2"><Badge tone={ORIGIN[l.origin_class] ?? "neutral"}>{l.origin_class.replace(/_/g, " ").toLowerCase()}</Badge>
              {l.not_my_buyer ? <Badge tone="red">not my buyer</Badge> : null}</div>
            <div className="divide-y divide-hairline rounded-[12px] border border-hairline bg-surface px-4">
              <Row k="Role" v={l.role_title} /><Row k="Company" v={l.company} /><Row k="Domain" v={l.domain} />
              <Row k="Email" v={l.email} /><Row k="Phone" v={l.phone} /><Row k="Country" v={l.country_code} /><Row k="Added" v={fmtDate(l.created_at)} />
            </div>
            <div className="rounded-[12px] border border-hairline bg-surface p-4" data-testid="lock-panel">
              <div className="text-[13px] font-semibold text-ink">Exclusivity</div>
              {l.lock?.locked_until ? (
                <p className="mt-1 text-[13px] text-ink-2">Locked to you for {lockDays} more days{shieldDays ? ` · Won shield ${shieldDays} days` : idleDays !== null && !l.lock.engaged_at ? ` · releases in ${idleDays} days if untouched` : ""}.</p>
              ) : <p className="mt-1 text-[13px] text-ink-2">No active lock.</p>}
            </div>
            <div className="grid gap-4 sm:grid-cols-2">
              <div><Label>Stage</Label><Select ariaLabel="Stage" value={l.crm_stage} onValueChange={(v) => patch({ crm_stage: v as Stage, won_shield_days: days })} options={STAGES.map((s) => ({ value: s, label: s }))} /></div>
              <div><Label>Reaction</Label><Select ariaLabel="Reaction" value={l.reaction_tag ?? undefined} placeholder="None" onValueChange={(v) => patch({ reaction_tag: v })} options={REACTIONS.map((r) => ({ value: r, label: r }))} /></div>
            </div>
            <div className="grid items-end gap-4 sm:grid-cols-2">
              <div><Label>Rating</Label><Stars value={l.rating_stars} onChange={(n) => patch({ rating_stars: n })} /></div>
              <div><Label htmlFor="shield">Won shield days (90-180)</Label><Input id="shield" type="number" min={90} max={180} className="num" value={days} onChange={(e) => setDays(Number(e.target.value))} /></div>
            </div>
            <div className="flex flex-wrap gap-2 border-t border-hairline pt-4">
              <Button variant="secondary" size="sm" disabled={l.not_my_buyer} onClick={async () => { await api.notMyBuyer(l.id); setL(await api.lead(l.id)); onChanged(); }}>Not my buyer</Button>
              {isAdmin ? <Button variant="danger" size="sm" onClick={() => setConfirm(true)}>Erase personal data</Button> : null}
            </div>
          </div>
        ) : <p className="text-[14px] text-ink-3">Loading…</p>}
        <Dialog open={confirm} onOpenChange={setConfirm}>
          <DialogContent title="Erase this person?" description="Name, email, phone and profile are removed from every surface. A keyed tombstone stops re-import. This cannot be undone.">
            <div className="flex justify-end gap-2">
              <Button variant="secondary" onClick={() => setConfirm(false)}>Keep</Button>
              <Button variant="danger" onClick={async () => { if (!l) return; await api.eraseLead(l.id); setConfirm(false); toast.success("Personal data erased"); onChanged(); onClose(); }}>Erase</Button>
            </div>
          </DialogContent>
        </Dialog>
      </SheetContent>
  );
}
