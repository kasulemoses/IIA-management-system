import type { Metadata } from "next";
import { Suspense } from "react";

import { NoAccess, PageHeader } from "@/components/ui/page-header";
import { serverFetch } from "@/lib/api/server";
import type { CatalogItem } from "@/lib/api/types";
import { can, requireStaff } from "@/lib/auth/session";

import { PageSkeleton } from "../../../page-skeleton";
import { InvoiceForm } from "./invoice-form";

export const metadata: Metadata = { title: "New invoice" };

async function NewInvoiceContent() {
  const me = await requireStaff();
  if (!can(me, "billing.invoices.manage")) return <NoAccess />;
  const items = await serverFetch<CatalogItem[]>("/billing/catalog?active_only=true");
  return (
    <>
      <PageHeader
        title="New invoice"
        description="Saved as a draft first. Issuing it assigns the number and emails the PDF."
      />
      <InvoiceForm items={items} />
    </>
  );
}

export default function NewInvoicePage() {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <NewInvoiceContent />
    </Suspense>
  );
}
