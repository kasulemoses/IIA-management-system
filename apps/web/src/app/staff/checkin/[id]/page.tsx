import type { Metadata } from "next";
import { Suspense } from "react";

import { NoAccess } from "@/components/ui/page-header";
import { can, requireStaff } from "@/lib/auth/session";

import { PageSkeleton } from "../../page-skeleton";
import { RegisterServiceWorker } from "../register-sw";
import { CheckInDesk } from "./desk";

export const metadata: Metadata = { title: "Check-in desk" };

async function DeskContent(props: PageProps<"/staff/checkin/[id]">) {
  const me = await requireStaff();
  if (!can(me, "checkin.scan")) return <NoAccess />;
  const { id } = await props.params;
  return (
    <>
      <RegisterServiceWorker />
      <CheckInDesk eventId={id} />
    </>
  );
}

export default function DeskPage(props: PageProps<"/staff/checkin/[id]">) {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <DeskContent {...props} />
    </Suspense>
  );
}
