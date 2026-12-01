import { Suspense } from "react";

import { PortalSidebar, PortalSidebarSkeleton } from "./portal-sidebar";

/** Frame for the member portal; each page checks the session itself (requireMember). */
export default function PortalLayout({ children }: LayoutProps<"/portal">) {
  return (
    <div className="mx-auto flex max-w-6xl flex-col gap-6 px-4 py-6 md:flex-row md:px-6">
      <aside className="md:w-52 md:shrink-0">
        <div className="md:sticky md:top-6">
          <Suspense fallback={<PortalSidebarSkeleton />}>
            <PortalSidebar />
          </Suspense>
        </div>
      </aside>
      <div className="min-w-0 flex-1">{children}</div>
    </div>
  );
}
