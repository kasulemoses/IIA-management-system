import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";

import { Card } from "@/components/ui/card";
import { NoAccess, PageHeader } from "@/components/ui/page-header";
import { serverFetch } from "@/lib/api/server";
import type { BillingAttention } from "@/lib/api/types";
import { can, requireStaff } from "@/lib/auth/session";
import { cn } from "@/lib/cn";

import { PageSkeleton } from "../page-skeleton";

export const metadata: Metadata = { title: "Billing" };

async function BillingOverviewContent() {
  const me = await requireStaff();
  if (!can(me, "billing.read")) return <NoAccess />;
  const a = await serverFetch<BillingAttention>("/billing/attention");

  const cards = [
    {
      label: "Payments awaiting confirmation",
      value: a.payments_awaiting_confirmation,
      href: "/staff/billing/payments?status=pending",
      hint: "Confirm to issue receipts.",
    },
    {
      label: "Statement lines to resolve",
      value: a.unmatched_statement_lines,
      href: "/staff/billing/reconciliation",
      hint: a.statement_lines_with_suggested_invoice
        ? `${a.statement_lines_with_suggested_invoice} quote an invoice number.`
        : "Money received but not yet linked.",
    },
    {
      label: "Payments with unallocated credit",
      value: a.payments_with_unallocated_credit,
      href: "/staff/billing/payments?view=credit",
      hint: "Overpayments to apply or refund.",
    },
    {
      label: "Overdue invoices",
      value: a.overdue_invoices,
      href: "/staff/billing/invoices?overdue=1",
      hint: "Past their due date.",
    },
    {
      label: "Part-paid invoices",
      value: a.partially_paid_invoices,
      href: "/staff/billing/invoices?status=partially_paid",
      hint: "Balance still outstanding.",
    },
  ];

  return (
    <>
      <PageHeader title="Billing" description="What needs Finance's attention today." />
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
        {cards.map((card) => (
          <Link key={card.label} href={card.href} className="group">
            <Card className="h-full transition-shadow group-hover:shadow-md">
              <p className="text-sm font-medium text-fg-muted">{card.label}</p>
              <p
                className={cn(
                  "mt-2 text-3xl font-semibold",
                  card.value ? "text-brand-800" : "text-fg-muted/60",
                )}
              >
                {card.value}
              </p>
              <p className="mt-1 text-xs text-fg-muted">{card.hint}</p>
            </Card>
          </Link>
        ))}
      </div>
    </>
  );
}

export default function BillingOverviewPage() {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <BillingOverviewContent />
    </Suspense>
  );
}
