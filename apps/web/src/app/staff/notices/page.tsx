import type { Metadata } from "next";
import { Suspense } from "react";

import { NoAccess, PageHeader } from "@/components/ui/page-header";
import { serverFetch } from "@/lib/api/server";
import type { StaffNotice } from "@/lib/api/types";
import { can, requireStaff } from "@/lib/auth/session";

import { PageSkeleton } from "../page-skeleton";
import { NoticeBoard } from "./notice-board";

export const metadata: Metadata = { title: "Portal notices" };

async function NoticesContent() {
  const me = await requireStaff();
  if (!can(me, "notifications.send")) return <NoAccess />;
  const notices = await serverFetch<StaffNotice[]>("/notices");
  return (
    <>
      <PageHeader
        title="Portal notices"
        description="Messages shown on members' portal dashboards. To email or text members as well, use Announcements."
      />
      <NoticeBoard notices={notices} />
    </>
  );
}

export default function NoticesPage() {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <NoticesContent />
    </Suspense>
  );
}
