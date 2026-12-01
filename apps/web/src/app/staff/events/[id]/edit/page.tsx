import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";

import { NoAccess, PageHeader } from "@/components/ui/page-header";
import { serverFetch } from "@/lib/api/server";
import type { EventRecord } from "@/lib/api/types";
import { can, requireStaff } from "@/lib/auth/session";

import { PageSkeleton } from "../../../page-skeleton";
import { EventForm } from "../../event-form";

export const metadata: Metadata = { title: "Edit event" };

async function EditEventContent(props: PageProps<"/staff/events/[id]/edit">) {
  const me = await requireStaff();
  if (!can(me, "events.manage")) return <NoAccess />;
  const { id } = await props.params;
  const event = await serverFetch<EventRecord>(`/events/${id}`);
  return (
    <>
      <p className="mb-2 text-sm">
        <Link href={`/staff/events/${event.id}`} className="text-brand-700 hover:underline">
          ← {event.title}
        </Link>
      </p>
      <PageHeader title="Edit event" />
      <EventForm event={event} />
    </>
  );
}

export default function EditEventPage(props: PageProps<"/staff/events/[id]/edit">) {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <EditEventContent {...props} />
    </Suspense>
  );
}
