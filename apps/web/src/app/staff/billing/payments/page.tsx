import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";

import { Badge } from "@/components/ui/badge";
import { buttonClasses } from "@/components/ui/button";
import { EmptyState, NoAccess, PageHeader } from "@/components/ui/page-header";
import { Pagination } from "@/components/ui/pagination";
import { RowLink } from "@/components/ui/row-link";
import { Table, Td, Th } from "@/components/ui/table";
import { serverFetch } from "@/lib/api/server";
import type { Page, Payment } from "@/lib/api/types";
import { can, requireStaff } from "@/lib/auth/session";
import { cn } from "@/lib/cn";
import { formatDate } from "@/lib/format";
import { formatMoney, METHOD_LABELS } from "@/lib/money";

import { PageSkeleton } from "../../page-skeleton";
import { PaymentStatusBadge } from "../../status-badges";

export const metadata: Metadata = { title: "Payments" };

const VIEWS = [
  { key: "pending", label: "Awaiting confirmation", query: "status=pending" },
  { key: "confirmed", label: "Confirmed", query: "status=confirmed" },
  { key: "credit", label: "Unallocated credit", query: "unallocated=true" },
  { key: "rejected", label: "Rejected", query: "status=rejected" },
  { key: "reversed", label: "Reversed", query: "status=reversed" },
  { key: "all", label: "All", query: "" },
];

function first(v: string | string[] | undefined) {
  return Array.isArray(v) ? v[0] : v;
}

async function PaymentsContent(props: PageProps<"/staff/billing/payments">) {
  const me = await requireStaff();
  if (!can(me, "billing.read")) return <NoAccess />;
  const sp = await props.searchParams;
  const key = first(sp.view) ?? first(sp.status) ?? "pending";
  const view = VIEWS.find((v) => v.key === key) ?? VIEWS[0];
  const page = Number(first(sp.page) ?? "1") || 1;
  const data = await serverFetch<Page<Payment>>(`/billing/payments?${view.query}&page=${page}&page_size=25`);

  return (
    <>
      <PageHeader
        title="Payments"
        actions={
          can(me, "billing.payments.record") && (
            <Link href="/staff/billing/payments/new" className={buttonClasses()}>
              Record payment
            </Link>
          )
        }
      />
      <nav aria-label="Payment status" className="mb-4 flex flex-wrap gap-2">
        {VIEWS.map((v) => (
          <Link
            key={v.key}
            href={`/staff/billing/payments?view=${v.key}`}
            aria-current={v.key === view.key ? "page" : undefined}
            className={cn(
              "rounded-full border px-3 py-1 text-sm",
              v.key === view.key
                ? "border-brand-700 bg-brand-700 text-white"
                : "border-border bg-surface text-fg-muted hover:text-fg",
            )}
          >
            {v.label}
          </Link>
        ))}
      </nav>

      {data.items.length === 0 ? (
        <EmptyState title="Nothing here" />
      ) : (
        <Table>
          <thead>
            <tr>
              <Th>Received</Th>
              <Th>From</Th>
              <Th>Method / reference</Th>
              <Th>For</Th>
              <Th>Status</Th>
              <Th className="text-right">Amount</Th>
            </tr>
          </thead>
          <tbody>
            {data.items.map((p) => (
              <RowLink key={p.id} href={`/staff/billing/payments/${p.id}`}>
                <Td className="whitespace-nowrap">
                  <Link href={`/staff/billing/payments/${p.id}`} className="font-medium text-brand-800 hover:underline">
                    {formatDate(p.received_on)}
                  </Link>
                </Td>
                <Td>{p.payer_name ?? p.allocations[0]?.customer_name ?? "—"}</Td>
                <Td>
                  {METHOD_LABELS[p.method]}
                  <p className="font-mono text-xs text-fg-muted">{p.external_reference ?? "—"}</p>
                </Td>
                <Td className="text-xs">
                  {p.allocations.map((a) => a.invoice_number).join(", ") || "—"}
                  {Number(p.unallocated) > 0 && p.status === "confirmed" && (
                    <Badge tone="warning" className="ml-1">
                      {formatMoney(p.unallocated, p.currency)} credit
                    </Badge>
                  )}
                </Td>
                <Td>
                  <PaymentStatusBadge status={p.status} />
                  {p.statement_verified && <p className="mt-1 text-xs text-success-700">✓ On statement</p>}
                </Td>
                <Td className="whitespace-nowrap text-right">{formatMoney(p.amount, p.currency)}</Td>
              </RowLink>
            ))}
          </tbody>
        </Table>
      )}
      <Pagination
        page={data.page}
        pageSize={data.page_size}
        total={data.total}
        basePath="/staff/billing/payments"
        params={{ view: view.key }}
      />
    </>
  );
}

export default function PaymentsPage(props: PageProps<"/staff/billing/payments">) {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <PaymentsContent {...props} />
    </Suspense>
  );
}
