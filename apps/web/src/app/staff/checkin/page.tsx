import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";

import { Badge } from "@/components/ui/badge";
import { Card } from "@/components/ui/card";
import { EmptyState, NoAccess, PageHeader } from "@/components/ui/page-header";
import { serverFetch } from "@/lib/api/server";
import type { CheckInEvent } from "@/lib/api/types";
import { can, requireStaff } from "@/lib/auth/session";
import { formatDateRange } from "@/lib/format";

import { PageSkeleton } from "../page-skeleton";
import { RegisterServiceWorker } from "./register-sw";

export const metadata: Metadata = { title: "Check-in" };

async function CheckInContent() {
  const me = await requireStaff();
  if (!can(me, "checkin.scan")) return <NoAccess />;
  const events = await serverFetch<CheckInEvent[]>("/checkin/events");
  return (
    <>
      <RegisterServiceWorker />
      <PageHeader
        title="Check-in"
        description="Pick an event to open its check-in desk. Open it once while online; it keeps working if the connection drops."
      />
      {events.length === 0 ? (
        <EmptyState title="No events to check in">Published in-person events show here from two months before.</EmptyState>
      ) : (
        <div className="grid gap-3 sm:grid-cols-2">
          {events.map((e) => (
            <Link key={e.id} href={`/staff/checkin/${e.id}`} className="group">
              <Card className="h-full p-4 transition-colors group-hover:border-brand-500">
                <div className="flex items-start justify-between gap-2">
                  <p className="font-medium text-brand-800">{e.title}</p>
                  {e.is_today && <Badge tone="success">Today</Badge>}
                </div>
                <p className="mt-1 text-sm text-fg-muted">{formatDateRange(e.starts_at, e.ends_at)}</p>
                {e.venue_name && <p className="text-sm text-fg-muted">{e.venue_name}</p>}
              </Card>
            </Link>
          ))}
        </div>
      )}
    </>
  );
}

export default function CheckInPage() {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <CheckInContent />
    </Suspense>
  );
}
