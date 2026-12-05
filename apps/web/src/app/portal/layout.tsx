import { Suspense } from "react";

import { AppShell } from "@/components/shell/app-shell";

import { BellPlaceholder, NotificationBell } from "./notification-bell";
import { PortalSidebar, PortalSidebarSkeleton } from "./portal-sidebar";

/** Member portal frame; each page checks the session itself (requireMember). */
export default function PortalLayout({ children }: LayoutProps<"/portal">) {
  return (
    <AppShell
      home="/portal"
      subtitle="Member portal"
      action={
        <Suspense fallback={<BellPlaceholder />}>
          <NotificationBell />
        </Suspense>
      }
      sidebar={
        <Suspense fallback={<PortalSidebarSkeleton />}>
          <PortalSidebar />
        </Suspense>
      }
    >
      {children}
    </AppShell>
  );
}
