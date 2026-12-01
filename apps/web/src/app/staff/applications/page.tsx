import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";

import { Badge } from "@/components/ui/badge";
import { buttonClasses } from "@/components/ui/button";
import { Input } from "@/components/ui/field";
import { EmptyState, NoAccess, PageHeader } from "@/components/ui/page-header";
import { Pagination } from "@/components/ui/pagination";
import { RowLink } from "@/components/ui/row-link";
import { Table, Td, Th } from "@/components/ui/table";
import { serverFetch } from "@/lib/api/server";
import type { ApplicationCounts, ApplicationSummary, Page } from "@/lib/api/types";
import { can, requireStaff } from "@/lib/auth/session";
import { cn } from "@/lib/cn";
import { formatDate } from "@/lib/format";

import { PageSkeleton } from "../page-skeleton";
import { IiaGlobalExport } from "./iia-global-export";
import { APPLICATION_STATUS } from "./labels";

export const metadata: Metadata = { title: "Applications" };

function first(v: string | string[] | undefined) {
  return Array.isArray(v) ? v[0] : v;
}

async function ApplicationsContent(props: PageProps<"/staff/applications">) {
  const me = await requireStaff();
  if (!can(me, "applications.review")) return <NoAccess />;
  const sp = await props.searchParams;
  const status = first(sp.status) ?? "submitted";
  const q = first(sp.q);
  const page = Number(first(sp.page) ?? "1") || 1;
  const qs = new URLSearchParams({ page: String(page), page_size: "25" });
  if (status === "overdue") qs.set("overdue", "true");
  else if (status !== "all") qs.set("status", status);
  if (q) qs.set("q", q);
  const [data, counts] = await Promise.all([
    serverFetch<Page<ApplicationSummary>>(`/applications?${qs}`),
    serverFetch<ApplicationCounts>("/applications/counts"),
  ]);
  const tabs: [string, string, number | null][] = [
    ["submitted", "To review", counts.counts.submitted],
    ["overdue", "Over 7 days", counts.overdue],
    ["returned", "With applicant", counts.counts.returned],
    ["approved", "Approved", null],
    ["rejected", "Rejected", null],
    ["withdrawn", "Withdrawn", null],
    ["all", "All", null],
  ];

  return (
    <>
      <PageHeader
        title="Applications"
        description="New membership applications. The target is a decision within 7 days of submission."
        actions={
          <a href="/apply" target="_blank" rel="noreferrer" className={buttonClasses("secondary")}>
            Public application page
          </a>
        }
      />
      {(counts.awaiting_export > 0 || counts.awaiting_global_id > 0) && (
        <IiaGlobalExport awaitingExport={counts.awaiting_export} awaitingId={counts.awaiting_global_id} />
      )}
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <nav aria-label="Application status" className="flex flex-wrap gap-2">
          {tabs.map(([value, label, count]) => (
            <Link
              key={value}
              href={`/staff/applications?status=${value}`}
              className={cn(
                "rounded-full px-3 py-1 text-sm",
                status === value ? "bg-brand-800 text-white" : "bg-surface-muted text-fg-muted hover:text-fg",
                value === "overdue" && count ? "text-danger-700" : "",
              )}
            >
              {label}
              {count ? ` (${count})` : ""}
            </Link>
          ))}
        </nav>
        <form className="flex gap-2">
          <input type="hidden" name="status" value={status} />
          <Input name="q" defaultValue={q} placeholder="Name, email or APP number" className="w-64" />
        </form>
      </div>
      {data.items.length === 0 ? (
        <EmptyState title="No applications here" />
      ) : (
        <Table>
          <thead>
            <tr>
              <Th>Applicant</Th>
              <Th>Category</Th>
              <Th>Status</Th>
              <Th>Submitted</Th>
              <Th>Waiting</Th>
              <Th>Fee</Th>
            </tr>
          </thead>
          <tbody>
            {data.items.map((a) => (
              <RowLink key={a.id} href={`/staff/applications/${a.id}`}>
                <Td>
                  <Link href={`/staff/applications/${a.id}`} className="font-medium text-brand-800 hover:underline">
                    {a.full_name}
                  </Link>
                  <span className="block text-xs text-fg-muted">
                    {a.reference} · {a.email}
                  </span>
                </Td>
                <Td className="text-sm">{a.category_name}</Td>
                <Td>
                  <Badge tone={APPLICATION_STATUS[a.status].tone}>{APPLICATION_STATUS[a.status].label}</Badge>
                  {a.returned_count > 0 && (
                    <span className="block text-xs text-fg-muted">Returned {a.returned_count}×</span>
                  )}
                </Td>
                <Td className="whitespace-nowrap text-sm">{formatDate(a.submitted_at)}</Td>
                <Td className="whitespace-nowrap text-sm">
                  {a.days_waiting === null ? (
                    "—"
                  ) : a.overdue ? (
                    <Badge tone="danger">{a.days_waiting} days</Badge>
                  ) : (
                    `${a.days_waiting} day${a.days_waiting === 1 ? "" : "s"}`
                  )}
                </Td>
                <Td>{a.fee_paid ? <Badge tone="success">Paid</Badge> : <Badge>Unpaid</Badge>}</Td>
              </RowLink>
            ))}
          </tbody>
        </Table>
      )}
      <Pagination page={page} pageSize={25} total={data.total} basePath="/staff/applications" params={{ status, q }} />
    </>
  );
}

export default function ApplicationsPage(props: PageProps<"/staff/applications">) {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <ApplicationsContent {...props} />
    </Suspense>
  );
}
