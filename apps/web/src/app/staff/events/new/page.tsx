import type { Metadata } from "next";
import { Suspense } from "react";

import { NoAccess, PageHeader } from "@/components/ui/page-header";
import { can, requireStaff } from "@/lib/auth/session";

import { PageSkeleton } from "../../page-skeleton";
import { EventForm } from "../event-form";

export const metadata: Metadata = { title: "New event" };

async function NewEventContent() {
  const me = await requireStaff();
  if (!can(me, "events.manage")) return <NoAccess />;
  return (
    <>
      <PageHeader title="New event" description="Saved as a draft. Add tickets and the programme, then publish." />
      <EventForm />
    </>
  );
}

export default function NewEventPage() {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <NewEventContent />
    </Suspense>
  );
}
