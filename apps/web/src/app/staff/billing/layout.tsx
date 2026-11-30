import { Suspense } from "react";

import { BillingTabs, BillingTabsView } from "./billing-tabs";

export default function BillingLayout({ children }: LayoutProps<"/staff/billing">) {
  return (
    <>
      {/* The active tab depends on the URL, known only at request time. */}
      <Suspense fallback={<BillingTabsView pathname={null} />}>
        <BillingTabs />
      </Suspense>
      {children}
    </>
  );
}
