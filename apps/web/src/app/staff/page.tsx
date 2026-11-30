import type { Metadata } from "next";
import { Suspense } from "react";
import Link from "next/link";

import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Card, CardDescription, CardTitle } from "@/components/ui/card";
import { PageHeader } from "@/components/ui/page-header";
import { serverFetch } from "@/lib/api/server";
import type { Approval, Page, StaffUser } from "@/lib/api/types";
import { can, requireStaff } from "@/lib/auth/session";

import { PageSkeleton } from "./page-skeleton";

export const metadata: Metadata = { title: "Staff dashboard" };

async function StaffDashboardContent() {
  const me = await requireStaff();
  const [pending, staff] = await Promise.all([
    can(me, "approvals.read")
      ? serverFetch<Page<Approval>>("/approvals?status=pending&page_size=5")
      : null,
    can(me, "staff.users.read") ? serverFetch<Page<StaffUser>>("/staff/users?page_size=1") : null,
  ]);
  const awaitingMe = pending?.items.filter((a) => a.requested_by.id !== me.user.id) ?? [];

  return (
    <>
      <PageHeader
        title={`Welcome, ${me.user.full_name.split(" ")[0]}`}
        description={
          <span className="flex flex-wrap items-center gap-1.5">
            Your roles:
            {me.roles.length ? (
              me.roles.map((r) => (
                <Badge key={r.key} tone="brand">
                  {r.name}
                </Badge>
              ))
            ) : (
              <span>none yet. Ask an administrator.</span>
            )}
          </span>
        }
      />

      {me.recovery_codes_left > 0 && me.recovery_codes_left <= 3 && (
        <Alert tone="warning" className="mb-6" title="Running low on recovery codes">
          You have {me.recovery_codes_left} left.{" "}
          <Link href="/staff/account" className="underline">
            Manage two-step verification
          </Link>
        </Alert>
      )}

      <div className="grid gap-4 md:grid-cols-3">
        {pending && (
          <Card>
            <CardTitle>Pending approvals</CardTitle>
            <p className="mt-2 text-3xl font-semibold text-brand-800">{pending.total}</p>
            <CardDescription>
              {can(me, "approvals.decide")
                ? `${awaitingMe.length} waiting for someone other than you to decide.`
                : "Requests waiting for a decision."}
            </CardDescription>
            <Link href="/staff/approvals" className="mt-3 inline-block text-sm text-brand-700 hover:underline">
              Open approvals →
            </Link>
          </Card>
        )}
        {staff && (
          <Card>
            <CardTitle>Staff accounts</CardTitle>
            <p className="mt-2 text-3xl font-semibold text-brand-800">{staff.total}</p>
            <Link href="/staff/users" className="mt-3 inline-block text-sm text-brand-700 hover:underline">
              Manage staff →
            </Link>
          </Card>
        )}
        <Card>
          <CardTitle>Coming next</CardTitle>
          <CardDescription>
            Membership, billing and events appear here as each phase is delivered.
          </CardDescription>
        </Card>
      </div>
    </>
  );
}

// Each page has its own boundary: on navigation between staff pages only the
// page re-renders, so a boundary in the shared layout would not cover it.
export default function StaffDashboard() {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <StaffDashboardContent />
    </Suspense>
  );
}
