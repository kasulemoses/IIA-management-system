import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";

import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/field";
import { EmptyState, NoAccess, PageHeader } from "@/components/ui/page-header";
import { Pagination } from "@/components/ui/pagination";
import { Table, Td, Th } from "@/components/ui/table";
import { serverFetch } from "@/lib/api/server";
import type { Page, SupportSummary } from "@/lib/api/types";
import { can, requireStaff } from "@/lib/auth/session";
import { cn } from "@/lib/cn";
import { formatDateTime } from "@/lib/format";

import { CATEGORY_LABELS } from "../../portal/support/labels";
import { PageSkeleton } from "../page-skeleton";

export const metadata: Metadata = { title: "Support requests" };

const STAFF_STATUS = {
  open: { label: "Needs a reply", tone: "warning" },
  answered: { label: "Waiting for member", tone: "brand" },
  closed: { label: "Closed", tone: "neutral" },
} as const;

function first(v: string | string[] | undefined) {
  return Array.isArray(v) ? v[0] : v;
}

async function SupportContent(props: PageProps<"/staff/support">) {
  const me = await requireStaff();
  if (!can(me, "support.manage")) return <NoAccess />;
  const sp = await props.searchParams;
  const status = first(sp.status) ?? "open";
  const q = first(sp.q);
  const page = Number(first(sp.page) ?? "1") || 1;
  const qs = new URLSearchParams({ page: String(page), page_size: "25" });
  if (status !== "all") qs.set("status", status);
  if (q) qs.set("q", q);
  const [data, counts] = await Promise.all([
    serverFetch<Page<SupportSummary>>(`/support-requests?${qs}`),
    serverFetch<Record<string, number>>("/support-requests/counts"),
  ]);
  const tabs: [string, string, number | null][] = [
    ["open", "Needs a reply", counts.open ?? 0],
    ["answered", "Waiting for member", counts.answered ?? 0],
    ["closed", "Closed", null],
    ["all", "All", null],
  ];

  return (
    <>
      <PageHeader title="Support requests" description="Questions members send from the portal. Members get your replies by email too." />
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <nav aria-label="Request status" className="flex flex-wrap gap-2">
          {tabs.map(([value, label, count]) => (
            <Link
              key={value}
              href={`/staff/support?status=${value}${q ? `&q=${encodeURIComponent(q)}` : ""}`}
              className={cn(
                "rounded-full px-3 py-1 text-sm",
                status === value ? "bg-brand-800 text-white" : "bg-surface-muted text-fg-muted hover:text-fg",
              )}
            >
              {label}
              {count ? ` (${count})` : ""}
            </Link>
          ))}
        </nav>
        <form className="flex gap-2">
          <input type="hidden" name="status" value={status} />
          <Input name="q" defaultValue={q} placeholder="Search subject, reference, member" className="w-72" />
        </form>
      </div>
      {data.items.length === 0 ? (
        <EmptyState title="No requests here" />
      ) : (
        <Table>
          <thead>
            <tr>
              <Th>Request</Th>
              <Th>Member</Th>
              <Th>Status</Th>
              <Th>Last message</Th>
            </tr>
          </thead>
          <tbody>
            {data.items.map((r) => (
              <tr key={r.id}>
                <Td>
                  <Link href={`/staff/support/${r.id}`} className="font-medium text-brand-700 hover:underline">
                    {r.subject}
                  </Link>
                  <span className="block text-xs text-fg-muted">
                    {r.reference} · {CATEGORY_LABELS[r.category]} · {r.message_count} message{r.message_count === 1 ? "" : "s"}
                  </span>
                </Td>
                <Td className="text-sm">{r.member_name}</Td>
                <Td>
                  <Badge tone={STAFF_STATUS[r.status].tone}>{STAFF_STATUS[r.status].label}</Badge>
                </Td>
                <Td className="whitespace-nowrap text-sm">{formatDateTime(r.last_message_at)}</Td>
              </tr>
            ))}
          </tbody>
        </Table>
      )}
      <Pagination page={page} pageSize={25} total={data.total} basePath="/staff/support" params={{ status, q }} />
    </>
  );
}

export default function SupportPage(props: PageProps<"/staff/support">) {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <SupportContent {...props} />
    </Suspense>
  );
}
