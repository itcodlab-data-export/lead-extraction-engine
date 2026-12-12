"use client";
import { useEffect, useState } from "react";
import { api, type Lead, type ScrapReason, type Stage } from "@/lib/api";
import { daysLeft, fmtDate } from "@/lib/utils";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent } from "@/components/ui/dialog";
import { Input, Label } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { Sheet, SheetContent } from "@/components/ui/sheet";
import { Stars } from "@/components/ui/stars";
import { toast } from "@/components/ui/sonner";
import { Ban, Copy } from "lucide-react";
import { Progress } from "@/components/ui/progress";

export const STAGES: Stage[] = ["New", "Contacted", "Qualified", "Won", "Lost"];
const REACTIONS = ["interested", "call back", "not now", "wrong person"];
const ORIGIN: Record<string, "blue" | "amber" | "neutral"> = { PUBLIC_SIGNAL: "blue", PRIVATE_PAID_AD: "amber", PRIVATE_UPLOAD: "neutral", PRIVATE_CRM: "neutral" };

const VERIFY: Record<string, { label: string; tone: "green" | "blue" | "amber" }> = {
  mx_verified: { label: "MX verified", tone: "green" }, phone_only: { label: "Phone only", tone: "amber" }, public_thread: { label: "Public thread", tone: "blue" },
};

const QA: Record<string, { label: string; tone: "green" | "amber" | "red" }> = {
  passed: { label: "Passed", tone: "green" }, review: { label: "Review", tone: "amber" }, scrap: { label: "Scrap", tone: "red" },
};
export const SCRAP_REASONS: { value: ScrapReason; label: string }[] = [
  { value: "not_a_buyer", label: "Not a buyer" }, { value: "broker", label: "Broker or agent" }, { value: "seller_ad", label: "Seller ad" },
  { value: "portal", label: "Listing portal" }, { value: "off_geo", label: "Wrong area" }, { value: "duplicate", label: "Duplicate" },
  { value: "spam", label: "Spam" }, { value: "other", label: "Other" },
];

export function QaBadge({ status }: { status?: string | null }) {
  const q = status ? QA[status] : undefined;
  return q ? <Badge tone={q.tone}>{q.label}</Badge> : <span className="text-[12px] text-ink-3">Not checked</span>;
}

export function TierBadge({ tier }: { tier?: string | null }) {
  return tier ? <Badge tone={tier === "HOT" ? "red" : "amber"}>{tier === "HOT" ? "Hot" : "Warm"}</Badge> : null;
}

/** The transparent 3-part lead score: ICP fit (40) + intent freshness (30) + contactability (30). HOT >= 75, WARM 60-74. */
function Quality({ l }: { l: Lead }) {
  if (l.lead_score == null) return null;
  const v = l.email_verification_status ? VERIFY[l.email_verification_status] : undefined;
  const parts: [string, number | null | undefined, number][] = [["ICP fit", l.icp_fit_score, 40], ["Intent freshness", l.intent_freshness_score, 30], ["Contactability", l.contactability_score, 30]];
  return (
    <section data-testid="lead-quality" className="space-y-3 rounded-[12px] border border-hairline bg-surface p-4">
      <div className="flex items-center justify-between gap-3">
        <div className="text-[13px] font-semibold text-ink">Lead score</div>
        <div className="flex items-center gap-2">{v ? <Badge tone={v.tone}>{v.label}</Badge> : null}<TierBadge tier={l.lead_tier} />
          <span className="num text-[22px] font-semibold leading-none text-ink">{l.lead_score}</span><span className="num text-[12px] text-ink-3">/ 100</span></div>
      </div>
      {parts.map(([k, n, max]) => (
        <div key={k}>
          <div className="mb-1 flex justify-between text-[12px]"><span className="text-ink-2">{k}</span><span className="num text-ink">{n ?? 0} / {max}</span></div>
          <Progress value={((n ?? 0) / max) * 100} label={k} />
        </div>
      ))}
      {l.last_seen_at ? <div className="num text-[12px] text-ink-3">Last seen {fmtDate(l.last_seen_at)}</div> : null}
    </section>
  );
}

function Intel({ l }: { l: Lead }) {
  if (!l.signal_reason_type) return null;
  const isPublic = !!l.platform;
  const copy = async () => { try { await navigator.clipboard.writeText(l.outreach_hook ?? ""); toast.success(isPublic ? "Reply hook copied" : "Outreach hook copied"); } catch { toast.error("Copy failed"); } };
  return (
    <section data-testid="outreach-intel" className="space-y-3 rounded-[12px] border border-hairline bg-white/70 p-4 backdrop-blur-sm">
      <div className="text-[13px] font-semibold text-ink">Outreach Intelligence — Why This Lead</div>
      {l.platform ? <Row k="Platform" v={<span className="flex items-center gap-2"><Badge tone="outline">{l.platform}</Badge>{l.public_handle ?? "Public Thread Author"}{l.freshness_badge ? <Badge tone="blue">{l.freshness_badge}</Badge> : null}</span>} /> : null}
      <Row k="Signal reason" v={<Badge tone="blue">{l.signal_reason_type}</Badge>} />
      {l.discovery ? <Row k="Found" v={l.discovery === "CONTAINER" ? "In a link you gave" : "Search"} /> : null}
      {l.sub_niche ? <Row k="Sub-niche" v={l.sub_niche.replace(/_/g, " ")} /> : null}
      <div><div className="text-[12px] text-ink-3">Pain / Achievement</div><p className="text-[14px] text-ink">{l.pain_or_achievement}</p></div>
      {l.buyer_quote ? (
        <div data-testid="buyer-quote"><div className="text-[12px] text-ink-3">Buyer&apos;s own words</div><p className="text-[14px] text-ink">“{l.buyer_quote}”</p>
          {l.parent_context ? <p className="mt-1 text-[12px] text-ink-3">On: {l.parent_context}</p> : null}</div>
      ) : <div><div className="text-[12px] text-ink-3">Evidence</div><p className="text-[13px] italic text-ink-2">{l.evidence_snippet}</p></div>}
      {l.public_contact_in_post ? <Row k="Contact shared by buyer" v={<span className="num">{l.public_contact_in_post}</span>} /> : null}
      <div className="flex flex-wrap gap-1">{l.matched_terms.map((t) => <Badge key={t} tone="outline">{t}</Badge>)}</div>
      {l.source_url ? <a href={l.source_url} target="_blank" rel="noopener noreferrer" className="block break-all text-[13px] text-primary hover:underline">{isPublic ? "Reply on the buyer's post" : l.source_url}</a> : null}
      <div className="rounded-[10px] bg-canvas p-3 text-[13px] text-ink"><div className="mb-1 text-[12px] text-ink-3">Outreach hook</div>{l.outreach_hook}</div>
      <Button size="sm" variant="secondary" onClick={copy}><Copy size={14} strokeWidth={1.5} /> {isPublic ? "Copy Reply Hook" : "Copy Outreach Hook"}</Button>
    </section>
  );
}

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
  const [why, setWhy] = useState<ScrapReason>("not_a_buyer");
  const [phrase, setPhrase] = useState("");
  const [scrapping, setScrapping] = useState(false);
  const scrap = async () => {
    if (!l) return;
    setScrapping(true);
    try {
      const r = await api.markScrap(l.id, why, phrase.trim() || undefined);
      toast.success(r.learned.length ? `Marked scrap. Future runs skip ${r.learned.length === 1 ? "this pattern" : `these ${r.learned.length} patterns`}.` : "Marked scrap.");
      setPhrase(""); setL(await api.lead(l.id)); onChanged();
    } catch { toast.error("Could not mark scrap"); } finally { setScrapping(false); }
  };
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
              {l.not_my_buyer ? <Badge tone="red">not my buyer</Badge> : null}<QaBadge status={l.qa_status} /></div>
            <Quality l={l} />
            <Intel l={l} />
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
            <div className="rounded-[12px] border border-hairline bg-surface p-4" data-testid="qa-panel">
              <div className="text-[13px] font-semibold text-ink">Quality check</div>
              <p className="mt-1 text-[13px] text-ink-2">{l.qa_reason ? `Result: ${l.qa_reason.replace(/^manual:/, "marked ").replace(/_/g, " ")}.` : "Not checked yet. Leads are checked after each run."}</p>
              {l.qa_status !== "scrap" ? (
                <div className="mt-3 grid items-end gap-3 sm:grid-cols-[1fr_1fr_auto]">
                  <div><Label>Reason</Label><Select ariaLabel="Scrap reason" value={why} onValueChange={(v) => setWhy(v as ScrapReason)} options={SCRAP_REASONS} /></div>
                  <div><Label htmlFor="scrap-phrase">Phrase to skip (optional)</Label><Input id="scrap-phrase" maxLength={60} placeholder="e.g. plot for sale" value={phrase} onChange={(e) => setPhrase(e.target.value)} /></div>
                  <Button variant="secondary" size="sm" disabled={scrapping} onClick={scrap}>Mark Scrap &amp; Learn</Button>
                </div>
              ) : null}
            </div>
            <div className="flex flex-wrap gap-2 border-t border-hairline pt-4">
              <Button variant="secondary" size="sm" disabled={l.not_my_buyer} onClick={async () => { await api.notMyBuyer(l.id); setL(await api.lead(l.id)); onChanged(); }}>Not my buyer</Button>
              {isAdmin && l.domain ? <Button variant="secondary" size="sm" onClick={async () => {
                try { await api.suppress(l.domain!, "junk"); toast.success(`${l.domain} suppressed. Future runs skip it.`); }
                catch { toast.error("Could not suppress domain"); }
              }}><Ban size={14} strokeWidth={1.5} /> Suppress Domain</Button> : null}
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
