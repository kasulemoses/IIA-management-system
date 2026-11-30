import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { Suspense } from "react";

import { Badge } from "@/components/ui/badge";
import { Card, CardTitle } from "@/components/ui/card";
import { NoAccess, PageHeader } from "@/components/ui/page-header";
import { Table, Td, Th } from "@/components/ui/table";
import { ApiError } from "@/lib/api/errors";
import { serverFetch } from "@/lib/api/server";
import type { Invoice } from "@/lib/api/types";
import { can, requireStaff } from "@/lib/auth/session";
import { formatDate, formatDateTime } from "@/lib/format";
import { formatMoney, METHOD_LABELS } from "@/lib/money";

import { PageSkeleton } from "../../../page-skeleton";
import { InvoiceStatusBadge, PaymentStatusBadge } from "../../../status-badges";
import { InvoiceActions } from "./invoice-actions";

export const metadata: Metadata = { title: "Invoice" };

async function InvoiceContent(props: PageProps<"/staff/billing/invoices/[id]">) {
  const me = await requireStaff();
  if (!can(me, "billing.read")) return <NoAccess />;
  const { id } = await props.params;
  let inv: Invoice;
  try {
    inv = await serverFetch<Invoice>(`/billing/invoices/${id}`);
  } catch (error) {
    if (error instanceof ApiError && [404, 422].includes(error.status)) notFound();
    throw error;
  }
  const c = inv.currency;

  return (
    <>
      <p className="mb-2 text-sm">
        <Link href="/staff/billing/invoices" className="text-brand-700 hover:underline">
          ← Invoices
        </Link>
      </p>
      <PageHeader
        title={inv.number ? `Invoice ${inv.number}` : "Draft invoice"}
        description={
          <span className="flex flex-wrap items-center gap-2">
            {inv.customer_name}
            <InvoiceStatusBadge status={inv.status} overdue={inv.is_overdue} />
          </span>
        }
        actions={
          <a
            href={`/api/v1/billing/invoices/${inv.id}/pdf`}
            target="_blank"
            rel="noreferrer"
            className="rounded-lg border border-border bg-surface px-4 py-2 text-sm font-medium hover:bg-surface-muted"
          >
            {inv.status === "draft" ? "Preview PDF" : "Download PDF"}
          </a>
        }
      />

      <div className="grid gap-6 xl:grid-cols-3">
        <div className="min-w-0 space-y-6 xl:col-span-2">
          <Table>
            <thead>
              <tr>
                <Th>Description</Th>
                <Th className="text-right">Qty</Th>
                <Th className="text-right">Unit price</Th>
                <Th className="text-right">Amount</Th>
              </tr>
            </thead>
            <tbody>
              {inv.lines.map((l) => (
                <tr key={l.id}>
                  <Td>{l.description}</Td>
                  <Td className="text-right">{Number(l.quantity)}</Td>
                  <Td className="whitespace-nowrap text-right">{formatMoney(l.unit_price, c)}</Td>
                  <Td className="whitespace-nowrap text-right">{formatMoney(l.line_total, c)}</Td>
                </tr>
              ))}
              <tr>
                <Td colSpan={3} className="text-right font-medium">Total</Td>
                <Td className="whitespace-nowrap text-right font-semibold">{formatMoney(inv.total, c)}</Td>
              </tr>
              {inv.status !== "draft" && inv.status !== "void" && (
                <>
                  <tr>
                    <Td colSpan={3} className="text-right text-fg-muted">Paid</Td>
                    <Td className="whitespace-nowrap text-right text-fg-muted">{formatMoney(inv.amount_paid, c)}</Td>
                  </tr>
                  <tr>
                    <Td colSpan={3} className="text-right font-medium">Balance</Td>
                    <Td className="whitespace-nowrap text-right font-semibold text-brand-800">
                      {formatMoney(inv.balance, c)}
                    </Td>
                  </tr>
                </>
              )}
            </tbody>
          </Table>

          <section>
            <h2 className="mb-3 text-lg font-semibold">Payments</h2>
            {inv.payments.length === 0 ? (
              <p className="text-sm text-fg-muted">No payments recorded.</p>
            ) : (
              <Table>
                <thead>
                  <tr>
                    <Th>Received</Th>
                    <Th>Method / reference</Th>
                    <Th>Status</Th>
                    <Th className="text-right">Applied</Th>
                  </tr>
                </thead>
                <tbody>
                  {inv.payments.map((p) => (
                    <tr key={p.payment_id}>
                      <Td className="whitespace-nowrap">{formatDate(p.received_on)}</Td>
                      <Td>
                        <Link href={`/staff/billing/payments/${p.payment_id}`} className="text-brand-700 hover:underline">
                          {METHOD_LABELS[p.method]}
                        </Link>
                        <p className="font-mono text-xs text-fg-muted">{p.external_reference ?? "—"}</p>
                        {p.receipt_number && <p className="text-xs">Receipt {p.receipt_number}</p>}
                      </Td>
                      <Td>
                        <PaymentStatusBadge status={p.status} />
                      </Td>
                      <Td className="whitespace-nowrap text-right">{formatMoney(p.amount, c)}</Td>
                    </tr>
                  ))}
                </tbody>
              </Table>
            )}
          </section>
        </div>

        <div className="space-y-6">
          <InvoiceActions
            invoice={inv}
            canManage={can(me, "billing.invoices.manage")}
            canRecord={can(me, "billing.payments.record")}
          />
          <Card>
            <CardTitle>Details</CardTitle>
            <dl className="mt-3 space-y-2 text-sm">
              {[
                ["Issued", inv.issue_date ? formatDate(inv.issue_date) : "Not yet"],
                ["Due", formatDate(inv.due_date)],
                ["Email", inv.customer_email ?? "—"],
                ["Phone", inv.customer_phone ?? "—"],
                ["Reference", inv.customer_reference ?? "—"],
                ["TIN", inv.customer_tin ?? "—"],
                ["Created by", inv.created_by?.full_name ?? "System"],
                ["Issued by", inv.issued_by ? `${inv.issued_by.full_name}, ${formatDateTime(inv.issued_at)}` : "—"],
              ].map(([k, v]) => (
                <div key={k} className="flex justify-between gap-4">
                  <dt className="text-fg-muted">{k}</dt>
                  <dd className="text-right">{v}</dd>
                </div>
              ))}
            </dl>
            {inv.void_reason && (
              <p className="mt-3 rounded-lg bg-danger-50 p-2 text-sm text-danger-700">
                Voided: {inv.void_reason}
              </p>
            )}
            {inv.notes && <p className="mt-3 text-sm text-fg-muted">{inv.notes}</p>}
            {inv.source !== "manual" && (
              <p className="mt-3">
                <Badge>Created by {inv.source.replaceAll("_", " ")}</Badge>
              </p>
            )}
          </Card>
        </div>
      </div>
    </>
  );
}

export default function InvoicePage(props: PageProps<"/staff/billing/invoices/[id]">) {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <InvoiceContent {...props} />
    </Suspense>
  );
}
