import { serverFetch } from "@/lib/api/server";
import type { PortalOverview } from "@/lib/api/types";
import { requireMember } from "@/lib/auth/session";

import { SignOutButton } from "../staff/sign-out-button";
import { StaffNav } from "../staff/staff-nav";

export async function PortalSidebar() {
  const me = await requireMember();
  const overview = await serverFetch<PortalOverview>("/portal/overview").catch(() => null);
  return (
    <>
      <StaffNav
        label="Member portal"
        home="/portal"
        items={[
          { href: "/portal", label: "Dashboard" },
          { href: "/portal/profile", label: "My profile" },
          { href: "/portal/billing", label: "Invoices & receipts" },
          { href: "/portal/events", label: "Events & tickets" },
          { href: "/portal/card", label: "Card & letters" },
          { href: "/portal/notices", label: "Notices", count: overview?.unread_notices },
          { href: "/portal/support", label: "Help & support" },
        ]}
      />
      <div className="mt-6 hidden border-t border-border pt-4 md:block">
        <p className="truncate text-sm font-medium text-fg">{me.user.full_name}</p>
        <p className="truncate text-xs text-fg-muted">{me.user.email}</p>
        <SignOutButton className="mt-3" />
      </div>
    </>
  );
}

export function PortalSidebarSkeleton() {
  return (
    <div className="space-y-2" aria-busy>
      {Array.from({ length: 6 }, (_, i) => (
        <div key={i} className="h-9 animate-pulse rounded-lg bg-border/60" />
      ))}
    </div>
  );
}
