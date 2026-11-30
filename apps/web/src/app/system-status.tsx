import { Badge } from "@/components/ui/badge";
import { Card, CardDescription, CardTitle } from "@/components/ui/card";
import { getHealth, getReadiness } from "@/lib/api/health";

/** Server component: reports whether the API and database are reachable. */
export async function SystemStatus() {
  const [health, readiness] = await Promise.allSettled([getHealth(), getReadiness()]);
  const apiUp = health.status === "fulfilled";
  const dbUp = readiness.status === "fulfilled" && readiness.value.database === "ok";

  return (
    <Card>
      <CardTitle>System status</CardTitle>
      <CardDescription>Live check of the backend services.</CardDescription>
      <dl className="mt-4 space-y-3 text-sm">
        <StatusRow label="API" up={apiUp} detail={apiUp ? `v${health.value.version}` : undefined} />
        <StatusRow label="Database" up={dbUp} />
      </dl>
    </Card>
  );
}

export function SystemStatusSkeleton() {
  return (
    <Card aria-busy>
      <CardTitle>System status</CardTitle>
      <CardDescription>Checking backend services…</CardDescription>
      <div className="mt-4 space-y-3">
        <div className="h-5 animate-pulse rounded bg-surface-muted" />
        <div className="h-5 animate-pulse rounded bg-surface-muted" />
      </div>
    </Card>
  );
}

function StatusRow({ label, up, detail }: { label: string; up: boolean; detail?: string }) {
  return (
    <div className="flex items-center justify-between">
      <dt className="text-fg-muted">{label}</dt>
      <dd className="flex items-center gap-2">
        {detail && <span className="font-mono text-xs text-fg-muted">{detail}</span>}
        <Badge tone={up ? "success" : "danger"}>{up ? "Operational" : "Unavailable"}</Badge>
      </dd>
    </div>
  );
}
