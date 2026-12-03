import type { Metadata } from "next";
import { Suspense } from "react";
import Link from "next/link";
import { notFound } from "next/navigation";

import { Badge } from "@/components/ui/badge";
import { Card, CardTitle } from "@/components/ui/card";
import { NoAccess, PageHeader } from "@/components/ui/page-header";
import { ApiError } from "@/lib/api/errors";
import { serverFetch } from "@/lib/api/server";
import type { Grant, Role, StaffSession, StaffUser } from "@/lib/api/types";
import { can, requireStaff } from "@/lib/auth/session";
import { formatDateTime } from "@/lib/format";

import { StaffStatusBadge } from "../../status-badges";
import { AccountActions } from "./account-actions";
import { AddRoleForm } from "./add-role-form";
import { GrantsTable } from "./grants-table";

import { PageSkeleton } from "../../page-skeleton";

export const metadata: Metadata = { title: "Staff member" };

async function StaffMemberPageContent(props: PageProps<"/staff/users/[id]">) {
  const me = await requireStaff();
  if (!can(me, "staff.users.read")) return <NoAccess />;
  const { id } = await props.params;

  let user: StaffUser;
  try {
    user = await serverFetch<StaffUser>(`/staff/users/${id}`);
  } catch (error) {
    if (error instanceof ApiError && (error.status === 404 || error.status === 422)) notFound();
    throw error;
  }

  const canManage = can(me, "staff.users.manage");
  const canGrant = can(me, "access.grants.manage") && can(me, "access.roles.read");
  const isSelf = user.id === me.user.id;

  const [grants, roles, sessions] = await Promise.all([
    serverFetch<Grant[]>(`/staff/users/${id}/grants`),
    canGrant ? serverFetch<Role[]>("/access/roles") : Promise.resolve([]),
    canManage ? serverFetch<StaffSession[]>(`/staff/users/${id}/sessions`) : Promise.resolve([]),
  ]);

  return (
    <>
      <p className="mb-2 text-sm">
        <Link href="/staff/users" className="text-brand-700 hover:underline">
          ← Staff & roles
        </Link>
      </p>
      <PageHeader
        title={user.full_name}
        description={
          <span className="flex flex-wrap items-center gap-2">
            {user.email} <StaffStatusBadge user={user} />
            {user.mfa_enabled ? (
              <Badge tone="success">Two-step on</Badge>
            ) : (
              <Badge>Two-step off</Badge>
            )}
          </span>
        }
      />

      <div className="grid gap-6 xl:grid-cols-3">
        <div className="min-w-0 space-y-6 xl:col-span-2">
          <section aria-labelledby="roles-heading">
            <h2 id="roles-heading" className="mb-3 text-lg font-semibold text-fg">
              Roles
            </h2>
            <GrantsTable grants={grants} canRevoke={canGrant && !isSelf} />
          </section>

          {canGrant && !isSelf && user.is_active && (
            <AddRoleForm userId={user.id} roles={roles} />
          )}
          {isSelf && (
            <p className="text-sm text-fg-muted">
              You can&apos;t change your own roles. Another administrator must do it.
            </p>
          )}
        </div>

        <div className="space-y-6 xl:max-w-none">
          <Card className="max-w-md xl:max-w-none">
            <CardTitle>Account</CardTitle>
            <dl className="mt-3 space-y-2 text-sm">
              <div className="flex justify-between gap-4">
                <dt className="text-fg-muted">Created</dt>
                <dd>{formatDateTime(user.created_at)}</dd>
              </div>
              <div className="flex justify-between gap-4">
                <dt className="text-fg-muted">Last sign-in</dt>
                <dd>{formatDateTime(user.last_login_at)}</dd>
              </div>
              {user.locked_until && (
                <div className="flex justify-between gap-4">
                  <dt className="text-fg-muted">Sign-in locked until</dt>
                  <dd className="font-medium text-danger-700">{formatDateTime(user.locked_until)}</dd>
                </div>
              )}
              <div className="flex justify-between gap-4">
                <dt className="text-fg-muted">Signed-in devices</dt>
                <dd>{canManage ? sessions.length : "—"}</dd>
              </div>
            </dl>
            {canManage && !isSelf && <AccountActions user={user} />}
          </Card>

          {can(me, "audit.read") && (
            <Link
              href={`/staff/audit?entity_id=${user.id}`}
              className="block text-sm text-brand-700 hover:underline"
            >
              View activity for this person →
            </Link>
          )}
        </div>
      </div>
    </>
  );
}

// Each page has its own boundary: on navigation between staff pages only the
// page re-renders, so a boundary in the shared layout would not cover it.
export default function StaffMemberPage(props: PageProps<"/staff/users/[id]">) {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <StaffMemberPageContent {...props} />
    </Suspense>
  );
}
