"use client";
import { api } from "@/lib/api";
import { useApi } from "@/lib/use-api";
import { fmtNum } from "@/lib/utils";
import { PageHeader } from "@/components/shell/page-header";
import { useSession } from "@/components/shell/session";
import { Badge } from "@/components/ui/badge";
import { Card } from "@/components/ui/card";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { DevConsole } from "./console";
import { TenantsPanel } from "./tenants";

function Radar() {
  const h = useApi(api.admin.connectors);
  return (
    <Card>
      <Table>
        <THead><TR><TH>Source</TH><TH>Pool</TH><TH className="text-right">Runs 24h</TH><TH className="text-right">Done</TH><TH className="text-right">Failed</TH><TH className="text-right">Blocked</TH><TH className="text-right">Rate limited</TH><TH>Credentials</TH></TR></THead>
        <TBody>{(h.data ?? []).map((c) => (
          <TR key={c.name}><TD className="font-medium capitalize">{c.name.replace(/_/g, " ")}</TD><TD className="text-ink-2">{c.pool.toLowerCase()}</TD>
            {[c.runs, c.done, c.failed, c.blocked, c.rate_limited].map((v, i) => <TD key={i} className="num text-right">{fmtNum(v)}</TD>)}
            <TD><Badge tone={c.missing_credentials.length ? "amber" : "green"}>{c.missing_credentials.length ? "missing" : "ok"}</Badge></TD></TR>))}
        </TBody>
      </Table>
    </Card>
  );
}

export default function AdminPage() {
  const me = useSession();
  if (me?.role !== "SUPER_ADMIN") return <PageHeader title="Admin" subtitle="Super admin access required." />;
  return (
    <>
      <PageHeader title="Admin" subtitle="Workspaces, credits, quotas and platform health" />
      <Tabs defaultValue="tenants">
        <TabsList><TabsTrigger value="tenants">Workspaces</TabsTrigger><TabsTrigger value="radar">Connector radar</TabsTrigger><TabsTrigger value="console">Developer console</TabsTrigger></TabsList>
        <TabsContent value="tenants"><TenantsPanel /></TabsContent>
        <TabsContent value="radar"><Radar /></TabsContent>
        <TabsContent value="console"><DevConsole /></TabsContent>
      </Tabs>
    </>
  );
}
