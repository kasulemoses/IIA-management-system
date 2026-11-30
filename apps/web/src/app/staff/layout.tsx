import { Suspense } from "react";

import { StaffSidebar, StaffSidebarSkeleton } from "./staff-sidebar";

/**
 * Static frame for the staff area. The sidebar reads the session behind its own
 * boundary, and each page checks access itself (requireStaff) behind loading.tsx,
 * so pages never wait for the layout and navigation stays instant.
 */
export default function StaffLayout({ children }: LayoutProps<"/staff">) {
  return (
    <div className="mx-auto flex max-w-7xl flex-col gap-6 px-4 py-6 md:flex-row md:px-6">
      <aside className="md:w-56 md:shrink-0">
        <div className="md:sticky md:top-6">
          <Suspense fallback={<StaffSidebarSkeleton />}>
            <StaffSidebar />
          </Suspense>
        </div>
      </aside>
      <div className="min-w-0 flex-1">{children}</div>
    </div>
  );
}
