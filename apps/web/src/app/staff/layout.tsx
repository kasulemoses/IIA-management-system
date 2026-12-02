import { Suspense } from "react";

import { AppShell } from "@/components/shell/app-shell";

import { StaffSidebar, StaffSidebarSkeleton } from "./staff-sidebar";

/**
 * Staff area frame. The sidebar reads the session behind its own boundary, and
 * each page checks access itself (requireStaff), so pages never wait for the menu.
 */
export default function StaffLayout({ children }: LayoutProps<"/staff">) {
  return (
    <AppShell
      home="/staff"
      subtitle="Staff"
      sidebar={
        <Suspense fallback={<StaffSidebarSkeleton />}>
          <StaffSidebar />
        </Suspense>
      }
    >
      {children}
    </AppShell>
  );
}
