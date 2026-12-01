import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { Suspense } from "react";

import { Card, CardTitle } from "@/components/ui/card";
import { NoAccess, PageHeader } from "@/components/ui/page-header";
import { Table, Td, Th } from "@/components/ui/table";
import { ApiError } from "@/lib/api/errors";
import { serverFetch } from "@/lib/api/server";
import type { InvoiceSummary, Organisation, Page, Payment } from "@/lib/api/types";
import { can, requireStaff } from "@/lib/auth/session";
import { formatDate, formatDateTime } from "@/lib/format";
import { formatMoney, METHOD_LABELS } from "@/lib/money";

import { PageSkeleton } from "../../../page-skeleton";
import { PaymentStatusBadge } from "../../../status-badges";
import { PaymentActions } from "./payment-actions";

export const metadata: Metadata = { title: "Payment" };

async function PaymentContent(props: PageProps<"/staff/billing/payments/[id]">) {
  const me = await requireStaff();
  if (!can(me, "billing.read")) return <NoAccess />;
  const { id } = await props.params;
  let p: Payment;
  try {
    p = await serverFetch<Payment>(`/billing/payments/${id}`);
  } catch (error) {
    if (error instanceof ApiError && [404, 422].includes(error.status)) notFound();
    throw error;
  }
  const canConfirm = can(me, "billing.payments.confirm");
  const org = canConfirm ? await serverFetch<Organisation>("/settings/organisation") : null;
  const needsCredit = p.status === "confirmed" && Number(p.unallocated) > 0;
  const openInvoices =
    canConfirm && needsCredit
      ? [
          ...(await serverFetch<Page<InvoiceSummary>>("/billing/invoices?status=issued&page_size=100")).items,
          ...(await serverFetch<Page<InvoiceSummary>>("/billing/invoices?status=partially_paid&page_size=100")).items,
        ]
      : [];

  return (
    <>
      <p className="mb-2 text-sm">
        <Link href="/staff/billing/payments" className="text-brand-700 hover:underline">
          ← Payments
        </Link>
      </p>
      <PageHeader
        title={`${formatMoney(p.amount, p.currency)} by ${METHOD_LABELS[p.method]}`}
        description={
          <span className="flex flex-wrap items-center gap-2">
            Received {formatDate(p.received_on)} <PaymentStatusBadge status={p.status} />
          </span>
        }
        actions={
          p.receipt_number && (
            <a
              href={`/api/v1/billing/payments/${p.id}/receipt.pdf`}
              target="_blank"
              rel="noreferrer"
              className="rounded-lg border border-border bg-surface px-4 py-2 text-sm font-medium hover:bg-surface-muted"
            >
              Receipt {p.receipt_number}
            </a>
          )
        }
      />
      <div className="grid gap-6 xl:grid-cols-3">
        <div className="min-w-0 space-y-6 xl:col-span-2">
          <Table>
            <thead>
              <tr>
                <Th>Invoice</Th>
                <Th>Billed to</Th>
                <Th className="text-right">Applied</Th>
              </tr>
            </thead>
            <tbody>
              {p.allocations.map((a) => (
                <tr key={a.invoice_id}>
                  <Td>
                    <Link href={`/staff/billing/invoices/${a.invoice_id}`} className="font-mono text-brand-700 hover:underline">
                      {a.invoice_number}
                    </Link>
                  </Td>
                  <Td>{a.customer_name}</Td>
                  <Td className="whitespace-nowrap text-right">{formatMoney(a.amount, p.currency)}</Td>
                </tr>
              ))}
              {Number(p.unallocated) > 0 && (
                <tr>
                  <Td colSpan={2} className="text-warning-700">Unallocated (credit)</Td>
                  <Td className="whitespace-nowrap text-right text-warning-700">{formatMoney(p.unallocated, p.currency)}</Td>
                </tr>
              )}
            </tbody>
          </Table>
        </div>
        <div className="space-y-6">
          {canConfirm && <PaymentActions
              payment={p}
              currentUserId={me.user.id}
              openInvoices={openInvoices}
              secondPersonRequired={org?.payments_require_second_person ?? true}
            />}
          <Card>
            <CardTitle>Details</CardTitle>
            <dl className="mt-3 space-y-2 text-sm">
              {[
                ["Paid by", p.payer_name ?? "—"],
                ["Phone", p.payer_phone ?? "—"],
                ["Reference", p.external_reference ?? "—"],
                ["On a statement", p.statement_verified ? "Yes" : "Not yet"],
                ["Recorded by", p.recorded_by?.full_name ?? (p.source === "statement" ? "Statement import" : "—")],
                ["Confirmed by", p.confirmed_by ? `${p.confirmed_by.full_name}, ${formatDateTime(p.confirmed_at)}` : "—"],
              ].map(([k, v]) => (
                <div key={k} className="flex justify-between gap-4">
                  <dt className="text-fg-muted">{k}</dt>
                  <dd className="text-right font-mono text-xs sm:font-sans sm:text-sm">{v}</dd>
                </div>
              ))}
            </dl>
            {p.notes && <p className="mt-3 text-sm text-fg-muted">{p.notes}</p>}
            {p.rejected_reason && <p className="mt-3 text-sm text-danger-700">Rejected: {p.rejected_reason}</p>}
            {p.reversal_reason && <p className="mt-3 text-sm text-danger-700">Reversed: {p.reversal_reason}</p>}
          </Card>
        </div>
      </div>
    </>
  );
}

export default function PaymentPage(props: PageProps<"/staff/billing/payments/[id]">) {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <PaymentContent {...props} />
    </Suspense>
  );
}
