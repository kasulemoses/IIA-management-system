import { can, requireStaff } from "@/lib/auth/session";

import { SignOutButton } from "./sign-out-button";
import { StaffNav, type NavItem } from "./staff-nav";

export async function StaffSidebar() {
  const me = await requireStaff();

  const items: NavItem[] = [
    { href: "/staff", label: "Dashboard" },
    ...(can(me, "staff.users.read") ? [{ href: "/staff/users", label: "Staff & roles" }] : []),
    ...(can(me, "applications.review") ? [{ href: "/staff/applications", label: "Applications" }] : []),
    ...(can(me, "members.read")
      ? [
          { href: "/staff/members", label: "Members" },
          { href: "/staff/renewals", label: "Renewals" },
          { href: "/staff/organisations", label: "Organisations" },
        ]
      : []),
    ...(can(me, "events.read") ? [{ href: "/staff/events", label: "Events" }] : []),
    ...(can(me, "checkin.scan") ? [{ href: "/staff/checkin", label: "Check-in" }] : []),
    ...(can(me, "billing.read") ? [{ href: "/staff/billing", label: "Billing" }] : []),
    ...(can(me, "support.manage") ? [{ href: "/staff/support", label: "Support requests" }] : []),
    ...(can(me, "notifications.send") ? [{ href: "/staff/notices", label: "Member notices" }] : []),
    ...(can(me, "billing.read") || can(me, "billing.fees.manage")
      ? [{ href: "/staff/fees", label: "Fees & categories" }]
      : []),
    { href: "/staff/approvals", label: "Approvals" },
    ...(can(me, "audit.read") ? [{ href: "/staff/audit", label: "Activity log" }] : []),
    ...(can(me, "settings.manage") ? [{ href: "/staff/settings", label: "Settings" }] : []),
    { href: "/staff/account", label: "My account" },
  ];

  return (
    <>
      <StaffNav items={items} />
      <div className="mt-6 hidden border-t border-border pt-4 md:block">
        <p className="truncate text-sm font-medium text-fg">{me.user.full_name}</p>
        <p className="truncate text-xs text-fg-muted">{me.user.email}</p>
        <SignOutButton className="mt-3" />
      </div>
    </>
  );
}

export function StaffSidebarSkeleton() {
  return (
    <div className="space-y-2" aria-busy>
      {Array.from({ length: 4 }, (_, i) => (
        <div key={i} className="h-9 animate-pulse rounded-lg bg-border/60" />
      ))}
    </div>
  );
}
