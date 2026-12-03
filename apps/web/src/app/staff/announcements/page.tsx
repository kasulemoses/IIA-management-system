import type { Metadata } from "next";
import { Suspense } from "react";

import { NoAccess, PageHeader } from "@/components/ui/page-header";
import { serverFetch } from "@/lib/api/server";
import type { Announcement, EventSummary, Page } from "@/lib/api/types";
import { can, requireStaff } from "@/lib/auth/session";

import { PageSkeleton } from "../page-skeleton";
import { AnnouncementBoard, type EventOption } from "./announcement-board";

export const metadata: Metadata = { title: "Announcements" };

async function AnnouncementsContent() {
  const me = await requireStaff();
  if (!can(me, "announcements.write")) return <NoAccess />;
  const [items, upcoming, past] = await Promise.all([
    serverFetch<Announcement[]>("/messaging/announcements"),
    can(me, "events.read")
      ? serverFetch<Page<EventSummary>>("/events?upcoming=true&page=1&page_size=50").catch(() => null)
      : null,
    can(me, "events.read")
      ? serverFetch<Page<EventSummary>>("/events?upcoming=false&page=1&page_size=10").catch(() => null)
      : null,
  ]);
  const events: EventOption[] = [...(upcoming?.items ?? []), ...(past?.items ?? [])]
    .filter((e) => e.status !== "draft" && e.status !== "cancelled")
    .map((e) => ({ id: e.id, title: e.title, starts_at: e.starts_at }));
  return (
    <>
      <PageHeader
        title="Announcements"
        description="Send one message to many members by email, SMS and the member portal. Each announcement is approved by management before it goes out."
      />
      <AnnouncementBoard announcements={items} events={events} />
    </>
  );
}

export default function AnnouncementsPage() {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <AnnouncementsContent />
    </Suspense>
  );
}
