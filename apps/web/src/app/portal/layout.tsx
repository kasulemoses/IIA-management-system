import { Suspense } from "react";

import { AppShell } from "@/components/shell/app-shell";

import { PortalSidebar, PortalSidebarSkeleton } from "./portal-sidebar";

/** Member portal frame; each page checks the session itself (requireMember). */
export default function PortalLayout({ children }: LayoutProps<"/portal">) {
  return (
    <AppShell
      home="/portal"
      subtitle="Member portal"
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
