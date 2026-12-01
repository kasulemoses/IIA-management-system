import type { Metadata } from "next";
import { Suspense } from "react";

import { Card, CardTitle } from "@/components/ui/card";
import { EmptyState, PageHeader } from "@/components/ui/page-header";
import { Table, Td, Th } from "@/components/ui/table";
import { serverFetch } from "@/lib/api/server";
import type { PortalInvoice, PortalOverview, PortalPayment } from "@/lib/api/types";
import { requireMember } from "@/lib/auth/session";
import { formatDate } from "@/lib/format";
import { formatMoney, METHOD_LABELS } from "@/lib/money";

import { PageSkeleton } from "../../staff/page-skeleton";
import { InvoiceStatusBadge } from "../../staff/status-badges";

export const metadata: Metadata = { title: "Invoices & receipts" };

const PDF_LINK = "text-sm font-medium text-brand-700 hover:underline";

async function BillingContent() {
  await requireMember();
  const [invoices, payments, overview] = await Promise.all([
    serverFetch<PortalInvoice[]>("/portal/invoices"),
    serverFetch<PortalPayment[]>("/portal/payments"),
    serverFetch<PortalOverview>("/portal/overview"),
  ]);
  const unpaid = invoices.filter((i) => i.status === "issued" || i.status === "partially_paid");

  return (
    <>
      <PageHeader title="Invoices & receipts" description="Your membership and event invoices, and receipts for confirmed payments." />

      {unpaid.length > 0 && overview.payment_instructions && (
        <Card className="mb-6">
          <CardTitle>How to pay</CardTitle>
          <p className="mt-2 text-sm whitespace-pre-line">{overview.payment_instructions}</p>
          <p className="mt-2 text-xs text-fg-muted">
            Quote the invoice number with your payment. Finance confirms it and your receipt appears below.
          </p>
        </Card>
      )}

      <section>
        <h2 className="mb-3 text-lg font-semibold">Invoices</h2>
        {invoices.length === 0 ? (
          <EmptyState title="No invoices yet" />
        ) : (
          <Table>
            <thead>
              <tr>
                <Th>Invoice</Th>
                <Th>For</Th>
                <Th>Status</Th>
                <Th className="text-right">Total</Th>
                <Th className="text-right">Balance</Th>
                <Th>
                  <span className="sr-only">Download</span>
                </Th>
              </tr>
            </thead>
            <tbody>
              {invoices.map((i) => (
                <tr key={i.id}>
                  <Td className="whitespace-nowrap">
                    <span className="font-mono text-xs">{i.number}</span>
                    <span className="block text-xs text-fg-muted">
                      {formatDate(i.issue_date)}
                      {i.due_date && i.balance !== "0.00" && i.status !== "void" && ` · due ${formatDate(i.due_date)}`}
                    </span>
                  </Td>
                  <Td className="max-w-xs text-sm">{i.description || "—"}</Td>
                  <Td>
                    <InvoiceStatusBadge status={i.status} overdue={i.is_overdue} />
                  </Td>
                  <Td className="whitespace-nowrap text-right">{formatMoney(i.total, i.currency)}</Td>
                  <Td className="whitespace-nowrap text-right font-medium">
                    {i.status === "void" ? "—" : formatMoney(i.balance, i.currency)}
                  </Td>
                  <Td className="text-right">
                    <a href={`/api/v1/portal/invoices/${i.id}/pdf`} target="_blank" rel="noreferrer" className={PDF_LINK}>
                      PDF
                    </a>
                  </Td>
                </tr>
              ))}
            </tbody>
          </Table>
        )}
      </section>

      <section className="mt-8">
        <h2 className="mb-3 text-lg font-semibold">Payments and receipts</h2>
        {payments.length === 0 ? (
          <EmptyState title="No confirmed payments yet">
            Payments show here once Finance has confirmed them.
          </EmptyState>
        ) : (
          <Table>
            <thead>
              <tr>
                <Th>Date</Th>
                <Th>Method</Th>
                <Th>For invoice</Th>
                <Th className="text-right">Amount</Th>
                <Th>Receipt</Th>
              </tr>
            </thead>
            <tbody>
              {payments.map((p) => (
                <tr key={p.id}>
                  <Td className="whitespace-nowrap">{formatDate(p.received_on)}</Td>
                  <Td className="text-sm">
                    {METHOD_LABELS[p.method] ?? p.method}
                    {p.external_reference && <span className="block font-mono text-xs text-fg-muted">{p.external_reference}</span>}
                  </Td>
                  <Td className="font-mono text-xs">{p.invoices.join(", ")}</Td>
                  <Td className="whitespace-nowrap text-right">{formatMoney(p.amount, p.currency)}</Td>
                  <Td>
                    {p.receipt_number ? (
                      <a href={`/api/v1/portal/payments/${p.id}/receipt.pdf`} target="_blank" rel="noreferrer" className={PDF_LINK}>
                        {p.receipt_number}
                      </a>
                    ) : (
                      "—"
                    )}
                  </Td>
                </tr>
              ))}
            </tbody>
          </Table>
        )}
        <p className="mt-3 text-xs text-fg-muted">
          A payment your employer made for several people is not listed here. Ask the secretariat for a copy of its receipt.
        </p>
      </section>
    </>
  );
}

export default function BillingPage() {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <BillingContent />
    </Suspense>
  );
}
