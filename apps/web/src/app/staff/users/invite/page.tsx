import type { Metadata } from "next";
import { Suspense } from "react";

import { NoAccess, PageHeader } from "@/components/ui/page-header";
import { serverFetch } from "@/lib/api/server";
import type { Role } from "@/lib/api/types";
import { can, requireStaff } from "@/lib/auth/session";

import { InviteForm } from "./invite-form";

import { PageSkeleton } from "../../page-skeleton";

export const metadata: Metadata = { title: "Invite staff member" };

async function InvitePageContent() {
  const me = await requireStaff();
  if (!can(me, "staff.users.manage")) return <NoAccess />;
  const roles =
    can(me, "access.grants.manage") && can(me, "access.roles.read")
      ? await serverFetch<Role[]>("/access/roles")
      : [];

  return (
    <>
      <PageHeader
        title="Invite staff member"
        description="They'll get an email with a link to set their password and turn on two-step verification."
      />
      <InviteForm roles={roles} />
    </>
  );
}

// Each page has its own boundary: on navigation between staff pages only the
// page re-renders, so a boundary in the shared layout would not cover it.
export default function InvitePage() {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <InvitePageContent />
    </Suspense>
  );
}
