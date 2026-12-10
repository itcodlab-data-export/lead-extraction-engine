"use client";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { api, ApiError, token } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input, Label } from "@/components/ui/input";
import { SignalBrandLogo } from "@/components/ui/signal-brand-logo";

export default function LoginPage() {
  const router = useRouter();
  const [f, setF] = useState({ tenant_id: "", login: "", password: "" });
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const submit = async (e: React.FormEvent) => {
    e.preventDefault(); setBusy(true); setErr(null);
    try { const r = await api.login(f.tenant_id.trim(), f.login.trim(), f.password); token.set(r.access_token); router.replace("/"); }
    catch (x) { setErr(x instanceof ApiError && x.status === 401 ? "Workspace, login or password is not correct." : "Could not reach the server."); }
    finally { setBusy(false); }
  };
  return (
    <div className="flex min-h-screen items-center justify-center px-4">
      <div className="ambient-wash" aria-hidden />
      <div className="w-full max-w-[440px]">
        <Card>
          <CardContent className="pt-8">
            <div className="mb-6"><SignalBrandLogo variant="stacked" /></div>
            <p className="mb-6 text-center text-[15px] text-ink-2">Sign in to your workspace</p>
            <form onSubmit={submit} className="space-y-4">
              <div><Label htmlFor="ws">Workspace ID</Label><Input id="ws" value={f.tenant_id} onChange={(e) => setF({ ...f, tenant_id: e.target.value })} placeholder="00000000-0000-0000-0000-000000000000" required /></div>
              <div><Label htmlFor="login">Login</Label><Input id="login" value={f.login} onChange={(e) => setF({ ...f, login: e.target.value })} autoComplete="username" required /></div>
              <div><Label htmlFor="pw">Password</Label><Input id="pw" type="password" value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} autoComplete="current-password" required /></div>
              {err ? <p role="alert" className="text-[13px] text-[#C4251C]">{err}</p> : null}
              <Button type="submit" className="w-full" disabled={busy}>{busy ? "Signing in…" : "Sign in"}</Button>
            </form>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
