"use client";
import { useState } from "react";
import { X } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";

/** Type-in chip list: Enter/comma adds a tag, the x removes one. No mock data — plain controlled string[]. */
export function TagInput({ value, onChange, placeholder, suggestions = [] }: {
  value: string[]; onChange: (v: string[]) => void; placeholder?: string; suggestions?: string[];
}) {
  const [draft, setDraft] = useState("");
  const add = (raw: string) => {
    const v = raw.trim();
    if (v && !value.includes(v)) onChange([...value, v]);
    setDraft("");
  };
  return (
    <div className="glass-tile flex min-h-10 flex-wrap items-center gap-1.5 px-2 py-1.5">
      {value.map((t) => (
        <Badge key={t} tone="blue" className="gap-1 pr-1">
          {t}
          <button type="button" aria-label={`Remove ${t}`} onClick={() => onChange(value.filter((x) => x !== t))} className="rounded-full p-0.5 hover:bg-black/5">
            <X size={11} strokeWidth={2} />
          </button>
        </Badge>
      ))}
      <Input list="tag-suggestions" value={draft} onChange={(e) => setDraft(e.target.value)}
        onKeyDown={(e) => { if (e.key === "Enter" || e.key === ",") { e.preventDefault(); add(draft); } if (e.key === "Backspace" && !draft && value.length) onChange(value.slice(0, -1)); }}
        placeholder={value.length ? "" : placeholder} className="h-7 flex-1 min-w-[120px] border-0 bg-transparent px-1 shadow-none focus:ring-0" />
      {suggestions.length ? <datalist id="tag-suggestions">{suggestions.map((s) => <option key={s} value={s} />)}</datalist> : null}
    </div>
  );
}
