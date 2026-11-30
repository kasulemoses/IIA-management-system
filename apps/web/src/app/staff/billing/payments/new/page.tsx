import type { Metadata } from "next";
import { Suspense } from "react";

import { NoAccess, PageHeader } from "@/components/ui/page-header";
import { serverFetch } from "@/lib/api/server";
import type { InvoiceSummary, Page } from "@/lib/api/types";
import { can, requireStaff } from "@/lib/auth/session";

import { PageSkeleton } from "../../../page-skeleton";
import { PaymentForm } from "./payment-form";

export const metadata: Metadata = { title: "Record payment" };

async function openInvoices(): Promise<InvoiceSummary[]> {
  const [issued, partial] = await Promise.all([
    serverFetch<Page<InvoiceSummary>>("/billing/invoices?status=issued&page_size=100"),
    serverFetch<Page<InvoiceSummary>>("/billing/invoices?status=partially_paid&page_size=100"),
  ]);
  return [...issued.items, ...partial.items];
}

async function NewPaymentContent(props: PageProps<"/staff/billing/payments/new">) {
  const me = await requireStaff();
  if (!can(me, "billing.payments.record")) return <NoAccess />;
  const sp = await props.searchParams;
  const invoiceId = typeof sp.invoice === "string" ? sp.invoice : undefined;
  const invoices = await openInvoices();
  return (
    <>
      <PageHeader
        title="Record a payment"
        description="For money received by cash, cheque, bank deposit or mobile money. Another finance officer confirms it before the receipt is issued."
      />
      <PaymentForm invoices={invoices} preselected={invoiceId} />
    </>
  );
}

export default function NewPaymentPage(props: PageProps<"/staff/billing/payments/new">) {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <NewPaymentContent {...props} />
    </Suspense>
  );
}
