import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { Suspense } from "react";

import { buttonClasses } from "@/components/ui/button";
import { NoAccess, PageHeader } from "@/components/ui/page-header";
import { ApiError } from "@/lib/api/errors";
import { serverFetch } from "@/lib/api/server";
import type { CheckInManifest } from "@/lib/api/types";
import { can, requireStaff } from "@/lib/auth/session";
import { formatDateRange } from "@/lib/format";

import { PageSkeleton } from "../../../page-skeleton";
import { LiveStats } from "./live-stats";

export const metadata: Metadata = { title: "Live check-in" };

async function LiveContent(props: PageProps<"/staff/events/[id]/checkin">) {
  const me = await requireStaff();
  if (!can(me, "checkin.scan")) return <NoAccess />;
  const { id } = await props.params;
  let m: CheckInManifest;
  try {
    m = await serverFetch<CheckInManifest>(`/events/${id}/checkin/manifest`);
  } catch (error) {
    if (error instanceof ApiError && [404, 422].includes(error.status)) notFound();
    throw error;
  }
  return (
    <>
      {can(me, "events.read") && (
        <p className="mb-2 text-sm">
          <Link href={`/staff/events/${id}`} className="text-brand-700 hover:underline">
            ← {m.title}
          </Link>
        </p>
      )}
      <PageHeader
        title="Live check-in"
        description={`${m.title} · ${formatDateRange(m.starts_at, m.ends_at)}`}
        actions={
          <>
            <Link href={`/staff/checkin/${id}`} className={buttonClasses("primary")}>
              Open desk
            </Link>
            {can(me, "events.read") && (
              <Link href={`/staff/events/${id}/attendance`} className={buttonClasses("secondary")}>
                Attendance
              </Link>
            )}
          </>
        }
      />
      <LiveStats
        eventId={id}
        sessions={m.sessions.map((s) => ({ id: s.id, title: s.title }))}
        canManage={can(me, "events.manage")}
      />
    </>
  );
}

export default function LivePage(props: PageProps<"/staff/events/[id]/checkin">) {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <LiveContent {...props} />
    </Suspense>
  );
}
