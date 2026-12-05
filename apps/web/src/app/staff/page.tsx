import type { Metadata } from "next";
import { Suspense } from "react";
import { FileText, LifeBuoy, ShieldCheck, UserPen, Users } from "lucide-react";
import Link from "next/link";

import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { PageHeader } from "@/components/ui/page-header";
import { StatTile } from "@/components/ui/stat-tile";
import { serverFetch } from "@/lib/api/server";
import type { ApplicationCounts, Approval, Page, ReportsOverview, StaffUser } from "@/lib/api/types";
import { can, requireStaff } from "@/lib/auth/session";

import { DashboardFigures } from "./dashboard-figures";
import { PageSkeleton } from "./page-skeleton";

export const metadata: Metadata = { title: "Staff dashboard" };

async function StaffDashboardContent() {
  const me = await requireStaff();
  const [pending, staff, support, changes] = await Promise.all([
    can(me, "approvals.read")
      ? serverFetch<Page<Approval>>("/approvals?status=pending&page_size=5")
      : null,
    can(me, "staff.users.read") ? serverFetch<Page<StaffUser>>("/staff/users?page_size=1") : null,
    can(me, "support.manage") ? serverFetch<Record<string, number>>("/support-requests/counts") : null,
    can(me, "members.read")
      ? serverFetch<Page<unknown>>("/profile-changes?status=pending&page_size=1")
      : null,
  ]);
  const [applications, overview] = await Promise.all([
    can(me, "applications.review") ? serverFetch<ApplicationCounts>("/applications/counts") : null,
    can(me, "reports.read") ? serverFetch<ReportsOverview>("/reports/overview") : null,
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

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {pending && (
          <StatTile
            label="Pending approvals"
            value={pending.total}
            icon={ShieldCheck}
            tone={awaitingMe.length > 0 ? "warning" : "brand"}
            href="/staff/approvals"
            linkLabel="Open approvals"
          >
            {can(me, "approvals.decide")
              ? `${awaitingMe.length} you can decide`
              : "Waiting for a decision"}
          </StatTile>
        )}
        {applications && (
          <StatTile
            label="Applications to review"
            value={applications.counts.submitted}
            icon={FileText}
            tone={applications.overdue > 0 ? "danger" : "brand"}
            href="/staff/applications"
            linkLabel="Open applications"
          >
            {applications.overdue > 0 ? (
              <span className="font-medium text-danger-700">{applications.overdue} waiting over 7 days</span>
            ) : applications.awaiting_export > 0 ? (
              `${applications.awaiting_export} to send to IIA Global`
            ) : (
              "None overdue"
            )}
          </StatTile>
        )}
        {support && (
          <StatTile
            label="Support requests"
            value={support.open ?? 0}
            icon={LifeBuoy}
            href="/staff/support"
            linkLabel="Open support"
          >
            Needing a reply
          </StatTile>
        )}
        {changes && (
          <StatTile
            label="Profile changes"
            value={changes.total}
            icon={UserPen}
            href="/staff/members/changes"
            linkLabel="Review changes"
          >
            Waiting for review
          </StatTile>
        )}
        {staff && (
          <StatTile label="Staff accounts" value={staff.total} icon={Users} href="/staff/users" linkLabel="Manage staff">
            With access to this system
          </StatTile>
        )}
      </div>
      {overview && <DashboardFigures data={overview} canSeeMembers={can(me, "members.read")} />}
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
