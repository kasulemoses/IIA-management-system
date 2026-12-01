import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";

import { buttonClasses } from "@/components/ui/button";
import { Input, Select } from "@/components/ui/field";
import { EmptyState, NoAccess, PageHeader } from "@/components/ui/page-header";
import { Pagination } from "@/components/ui/pagination";
import { RowLink } from "@/components/ui/row-link";
import { Table, Td, Th } from "@/components/ui/table";
import { serverFetch } from "@/lib/api/server";
import type { InvoiceSummary, Page } from "@/lib/api/types";
import { can, requireStaff } from "@/lib/auth/session";
import { formatDate } from "@/lib/format";
import { formatMoney } from "@/lib/money";

import { PageSkeleton } from "../../page-skeleton";
import { InvoiceStatusBadge } from "../../status-badges";

export const metadata: Metadata = { title: "Invoices" };

const STATUSES = [
  ["", "All statuses"],
  ["draft", "Draft"],
  ["issued", "Issued"],
  ["partially_paid", "Part paid"],
  ["paid", "Paid"],
  ["void", "Void"],
] as const;

function first(v: string | string[] | undefined) {
  return Array.isArray(v) ? v[0] : v;
}

async function InvoicesContent(props: PageProps<"/staff/billing/invoices">) {
  const me = await requireStaff();
  if (!can(me, "billing.read")) return <NoAccess />;
  const sp = await props.searchParams;
  const q = first(sp.q);
  const status = first(sp.status);
  const overdue = first(sp.overdue);
  const page = Number(first(sp.page) ?? "1") || 1;

  const qs = new URLSearchParams({ page: String(page), page_size: "25" });
  if (q) qs.set("q", q);
  if (status) qs.set("status", status);
  if (overdue) qs.set("overdue", "true");
  const data = await serverFetch<Page<InvoiceSummary>>(`/billing/invoices?${qs.toString()}`);

  return (
    <>
      <PageHeader
        title={overdue ? "Overdue invoices" : "Invoices"}
        actions={
          can(me, "billing.invoices.manage") && (
            <Link href="/staff/billing/invoices/new" className={buttonClasses()}>
              New invoice
            </Link>
          )
        }
      />
      <form className="mb-4 flex flex-wrap gap-2" role="search">
        <div className="w-full sm:w-72">
          <Input name="q" defaultValue={q} placeholder="Number, name, email or reference" aria-label="Search invoices" />
        </div>
        <div className="w-44">
          <Select name="status" defaultValue={status ?? ""} aria-label="Status">
            {STATUSES.map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </Select>
        </div>
        <button type="submit" className={buttonClasses("secondary")}>
          Filter
        </button>
      </form>

      {data.items.length === 0 ? (
        <EmptyState title="No invoices found" />
      ) : (
        <Table>
          <thead>
            <tr>
              <Th>Invoice</Th>
              <Th>Billed to</Th>
              <Th>Status</Th>
              <Th className="text-right">Total</Th>
              <Th className="text-right">Balance</Th>
              <Th>Due</Th>
            </tr>
          </thead>
          <tbody>
            {data.items.map((inv) => (
              <RowLink key={inv.id} href={`/staff/billing/invoices/${inv.id}`}>
                <Td>
                  <Link href={`/staff/billing/invoices/${inv.id}`} className="font-mono text-sm font-medium text-brand-800 hover:underline">
                    {inv.number ?? "Draft"}
                  </Link>
                </Td>
                <Td>
                  <p>{inv.customer_name}</p>
                  {inv.customer_reference && <p className="text-xs text-fg-muted">{inv.customer_reference}</p>}
                </Td>
                <Td>
                  <InvoiceStatusBadge status={inv.status} overdue={inv.is_overdue} />
                </Td>
                <Td className="whitespace-nowrap text-right">{formatMoney(inv.total, inv.currency)}</Td>
                <Td className="whitespace-nowrap text-right">
                  {inv.status === "void" ? "—" : formatMoney(inv.balance, inv.currency)}
                </Td>
                <Td className="whitespace-nowrap text-fg-muted">{formatDate(inv.due_date)}</Td>
              </RowLink>
            ))}
          </tbody>
        </Table>
      )}
      <Pagination
        page={data.page}
        pageSize={data.page_size}
        total={data.total}
        basePath="/staff/billing/invoices"
        params={{ q, status, overdue }}
      />
    </>
  );
}

export default function InvoicesPage(props: PageProps<"/staff/billing/invoices">) {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <InvoicesContent {...props} />
    </Suspense>
  );
}
