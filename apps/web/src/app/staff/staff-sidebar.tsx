import { SidebarFooter } from "@/components/shell/app-shell";
import { SideNav, SideNavSkeleton, type SideNavGroup } from "@/components/shell/side-nav";
import { serverFetch } from "@/lib/api/server";
import type { ApplicationCounts, Approval, DeliverySummary, Page } from "@/lib/api/types";
import { can, requireStaff } from "@/lib/auth/session";

import { SignOutButton } from "./sign-out-button";

function initials(name: string): string {
  return name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((p) => p[0]?.toUpperCase())
    .join("");
}

/** Numbers that need someone's attention; a failure here never breaks the menu. */
async function attention(me: Awaited<ReturnType<typeof requireStaff>>) {
  const [approvals, applications, support, messages, cpd] = await Promise.all([
    can(me, "approvals.decide")
      ? serverFetch<Page<Approval>>("/approvals?status=pending&page_size=50").catch(() => null)
      : null,
    can(me, "applications.review") ? serverFetch<ApplicationCounts>("/applications/counts").catch(() => null) : null,
    can(me, "support.manage")
      ? serverFetch<Record<string, number>>("/support-requests/counts").catch(() => null)
      : null,
    can(me, "messages.read") ? serverFetch<DeliverySummary>("/messaging/summary").catch(() => null) : null,
    can(me, "cpd.manage") ? serverFetch<unknown[]>("/cpd/submissions?status=pending").catch(() => null) : null,
  ]);
  return {
    approvals: approvals?.items.filter((a) => a.requested_by.id !== me.user.id).length ?? 0,
    applications: applications?.counts.submitted ?? 0,
    support: support?.open ?? 0,
    failedMessages: messages?.failed ?? 0,
    cpd: cpd?.length ?? 0,
  };
}

export async function StaffSidebar() {
  const me = await requireStaff();
  const counts = await attention(me);

  const groups: SideNavGroup[] = [
    {
      items: [
        { href: "/staff", label: "Dashboard", icon: "dashboard" },
        ...(can(me, "reports.read") ? [{ href: "/staff/reports", label: "Reports", icon: "reports" as const }] : []),
      ],
    },
    {
      label: "Membership",
      items: [
        ...(can(me, "applications.review")
          ? [{ href: "/staff/applications", label: "Applications", icon: "applications" as const, count: counts.applications }]
          : []),
        ...(can(me, "members.read")
          ? [
              { href: "/staff/members", label: "Members", icon: "members" as const },
              { href: "/staff/renewals", label: "Renewals", icon: "renewals" as const },
              { href: "/staff/organisations", label: "Organisations", icon: "organisations" as const },
            ]
          : []),
        ...(can(me, "cpd.manage")
          ? [{ href: "/staff/cpd", label: "CPD", icon: "cpd" as const, count: counts.cpd }]
          : []),
      ],
    },
    {
      label: "Events",
      items: [
        ...(can(me, "events.read") ? [{ href: "/staff/events", label: "Events", icon: "events" as const }] : []),
        ...(can(me, "checkin.scan") ? [{ href: "/staff/checkin", label: "Check-in", icon: "checkin" as const }] : []),
      ],
    },
    {
      label: "Finance",
      items: [
        ...(can(me, "billing.read") ? [{ href: "/staff/billing", label: "Billing", icon: "billing" as const }] : []),
        ...(can(me, "billing.read") || can(me, "billing.fees.manage")
          ? [{ href: "/staff/fees", label: "Fees & categories", icon: "fees" as const }]
          : []),
      ],
    },
    {
      label: "Communication",
      items: [
        ...(can(me, "support.manage")
          ? [{ href: "/staff/support", label: "Support requests", icon: "support" as const, count: counts.support }]
          : []),
        ...(can(me, "announcements.write")
          ? [{ href: "/staff/announcements", label: "Announcements", icon: "announce" as const }]
          : []),
        ...(can(me, "notifications.send")
          ? [{ href: "/staff/notices", label: "Portal notices", icon: "notices" as const }]
          : []),
        ...(can(me, "messages.read")
          ? [{ href: "/staff/messages", label: "Messages", icon: "mail" as const, count: counts.failedMessages }]
          : []),
      ],
    },
    {
      label: "Administration",
      items: [
        { href: "/staff/approvals", label: "Approvals", icon: "approvals", count: counts.approvals },
        ...(can(me, "staff.users.read") ? [{ href: "/staff/users", label: "Staff & roles", icon: "staff" as const }] : []),
        ...(can(me, "audit.read") ? [{ href: "/staff/audit", label: "Activity log", icon: "audit" as const }] : []),
        ...(can(me, "settings.manage") ? [{ href: "/staff/settings", label: "Settings", icon: "settings" as const }] : []),
        { href: "/staff/account", label: "My account", icon: "account" },
      ],
    },
  ];

  return (
    <>
      <SideNav groups={groups} home="/staff" label="Staff" />
      <SidebarFooter>
        <div className="flex items-center gap-3 px-2">
          <span aria-hidden className="grid size-9 shrink-0 place-items-center rounded-full bg-brand-100 text-xs font-semibold text-brand-800">
            {initials(me.user.full_name)}
          </span>
          <div className="min-w-0 flex-1">
            <p className="truncate text-sm font-medium text-fg">{me.user.full_name}</p>
            <p className="truncate text-xs text-fg-muted">{me.user.email}</p>
          </div>
        </div>
        <SignOutButton className="mt-3 w-full" />
      </SidebarFooter>
    </>
  );
}

export function StaffSidebarSkeleton() {
  return <SideNavSkeleton />;
}
