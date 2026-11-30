import type { Metadata } from "next";
import { Suspense } from "react";

import { Card } from "@/components/ui/card";
import { EmptyState, NoAccess, PageHeader } from "@/components/ui/page-header";
import { Table, Th } from "@/components/ui/table";
import { serverFetch } from "@/lib/api/server";
import type { InvoiceSummary, Page, StatementImport, StatementLine } from "@/lib/api/types";
import { can, requireStaff } from "@/lib/auth/session";
import { formatDateTime } from "@/lib/format";

import { PageSkeleton } from "../../page-skeleton";
import { StatementLineRow } from "./statement-line-row";
import { StatementUpload } from "./statement-upload";

export const metadata: Metadata = { title: "Statements" };

async function ReconciliationContent() {
  const me = await requireStaff();
  if (!can(me, "billing.read")) return <NoAccess />;
  const canResolve = can(me, "billing.payments.confirm");
  const [imports, lines, issued, partial] = await Promise.all([
    serverFetch<Page<StatementImport>>("/billing/statements?page_size=10"),
    serverFetch<Page<StatementLine>>("/billing/statement-lines?status=unmatched&page_size=100"),
    canResolve ? serverFetch<Page<InvoiceSummary>>("/billing/invoices?status=issued&page_size=100") : null,
    canResolve ? serverFetch<Page<InvoiceSummary>>("/billing/invoices?status=partially_paid&page_size=100") : null,
  ]);
  const openInvoices = [...(issued?.items ?? []), ...(partial?.items ?? [])];

  return (
    <>
      <PageHeader
        title="Statements"
        description="Upload MTN, Airtel or bank statements (CSV) to confirm money received and find payments nobody recorded."
      />
      {canResolve && <StatementUpload />}

      <section className="mt-8">
        <h2 className="mb-3 text-lg font-semibold">
          Money received, not yet linked {lines.total > 0 && <span className="text-fg-muted">({lines.total})</span>}
        </h2>
        {lines.items.length === 0 ? (
          <EmptyState title="Everything is matched">Lines appear here after you import a statement.</EmptyState>
        ) : (
          <Table>
            <thead>
              <tr>
                <Th>Date</Th>
                <Th>From</Th>
                <Th>Reference / narration</Th>
                <Th className="text-right">Amount</Th>
                {canResolve && <Th><span className="sr-only">Actions</span></Th>}
              </tr>
            </thead>
            <tbody>
              {lines.items.map((line) => (
                <StatementLineRow key={line.id} line={line} invoices={openInvoices} canResolve={canResolve} />
              ))}
            </tbody>
          </Table>
        )}
      </section>

      <section className="mt-8">
        <h2 className="mb-3 text-lg font-semibold">Recent imports</h2>
        {imports.items.length === 0 ? (
          <p className="text-sm text-fg-muted">No statements imported yet.</p>
        ) : (
          <Card className="p-0">
            <ul className="divide-y divide-border text-sm">
              {imports.items.map((b) => (
                <li key={b.id} className="flex flex-wrap items-center justify-between gap-2 px-5 py-3">
                  <span>
                    <span className="font-medium uppercase">{b.source}</span> · {b.filename}
                    <span className="block text-xs text-fg-muted">
                      {formatDateTime(b.uploaded_at)} by {b.uploaded_by?.full_name ?? "—"}
                    </span>
                  </span>
                  <span className="text-xs text-fg-muted">
                    {b.credit_count} in · {b.matched_count} matched · {b.duplicate_count} already imported ·{" "}
                    {b.row_count} rows
                  </span>
                </li>
              ))}
            </ul>
          </Card>
        )}
      </section>
    </>
  );
}

export default function ReconciliationPage() {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <ReconciliationContent />
    </Suspense>
  );
}
