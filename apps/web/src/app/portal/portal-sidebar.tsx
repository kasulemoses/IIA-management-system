import { SidebarFooter } from "@/components/shell/app-shell";
import { SideNav, SideNavSkeleton } from "@/components/shell/side-nav";
import { serverFetch } from "@/lib/api/server";
import type { PortalOverview } from "@/lib/api/types";
import { requireMember } from "@/lib/auth/session";

import { SignOutButton } from "../staff/sign-out-button";

export async function PortalSidebar() {
  const me = await requireMember();
  const overview = await serverFetch<PortalOverview>("/portal/overview").catch(() => null);
  return (
    <>
      <SideNav
        label="Member portal"
        home="/portal"
        groups={[
          {
            items: [
              { href: "/portal", label: "Dashboard", icon: "dashboard" },
              { href: "/portal/profile", label: "My profile", icon: "profile" },
              { href: "/portal/card", label: "Card & letters", icon: "card" },
            ],
          },
          {
            label: "Payments & events",
            items: [
              { href: "/portal/billing", label: "Invoices & receipts", icon: "invoices", count: overview?.outstanding.count },
              { href: "/portal/events", label: "Events & tickets", icon: "tickets" },
              { href: "/portal/cpd", label: "CPD & certificates", icon: "cpd" },
            ],
          },
          {
            label: "Stay in touch",
            items: [
              { href: "/portal/notices", label: "Notices", icon: "bell", count: overview?.unread_notices },
              { href: "/portal/support", label: "Help & support", icon: "support" },
            ],
          },
        ]}
      />
      <SidebarFooter>
        <div className="px-2">
          <p className="truncate text-sm font-medium text-fg">{me.user.full_name}</p>
          <p className="truncate text-xs text-fg-muted">{me.user.email}</p>
        </div>
        <SignOutButton className="mt-3 w-full" />
      </SidebarFooter>
    </>
  );
}

export function PortalSidebarSkeleton() {
  return <SideNavSkeleton />;
}
