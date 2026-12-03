import type { Metadata } from "next";
import { Suspense } from "react";
import Link from "next/link";

import { Card } from "@/components/ui/card";
import { EmptyState, PageHeader } from "@/components/ui/page-header";
import { Pagination } from "@/components/ui/pagination";
import { serverFetch } from "@/lib/api/server";
import type { Approval, ApprovalStatus, Page } from "@/lib/api/types";
import { can, requireStaff } from "@/lib/auth/session";
import { cn } from "@/lib/cn";
import { formatDateTime } from "@/lib/format";

import { ApprovalStatusBadge } from "../status-badges";
import { ApprovalActions } from "./approval-actions";

import { PageSkeleton } from "../page-skeleton";

export const metadata: Metadata = { title: "Approvals" };

const TABS: { status: ApprovalStatus; label: string }[] = [
  { status: "pending", label: "Pending" },
  { status: "approved", label: "Approved" },
  { status: "rejected", label: "Rejected" },
  { status: "cancelled", label: "Cancelled" },
];

async function ApprovalsPageContent(props: PageProps<"/staff/approvals">) {
  const me = await requireStaff();
  const sp = await props.searchParams;
  const status = (TABS.find((t) => t.status === sp.status)?.status ?? "pending") as ApprovalStatus;
  const page = Number(sp.page ?? "1") || 1;
  const seeAll = can(me, "approvals.read");

  const qs = new URLSearchParams({ status, page: String(page), page_size: "20" });
  if (!seeAll) qs.set("mine", "true");
  const data = await serverFetch<Page<Approval>>(`/approvals?${qs.toString()}`);
  const canDecide = can(me, "approvals.decide");

  return (
    <>
      <PageHeader
        title="Approvals"
        description={
          seeAll
            ? "Sensitive changes need a second person. Nobody can approve their own request or one that affects them."
            : "Requests you have made."
        }
      />

      <nav aria-label="Approval status" className="mb-4 flex gap-1 border-b border-border">
        {TABS.map((t) => (
          <Link
            key={t.status}
            href={`/staff/approvals?status=${t.status}`}
            aria-current={t.status === status ? "page" : undefined}
            className={cn(
              "-mb-px border-b-2 px-3 py-2 text-sm font-medium",
              t.status === status
                ? "border-brand-700 text-brand-800"
                : "border-transparent text-fg-muted hover:text-fg",
            )}
          >
            {t.label}
          </Link>
        ))}
      </nav>

      {data.items.length === 0 ? (
        <EmptyState title={`No ${status} requests`} />
      ) : (
        <ul className="space-y-3">
          {data.items.map((a) => {
            const mine = a.requested_by.id === me.user.id;
            const aboutMe = a.target_user?.id === me.user.id;
            return (
              <li key={a.id}>
                <Card className="p-5">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div className="min-w-0">
                      <p className="font-medium text-fg">{a.summary}</p>
                      <p className="mt-1 text-sm text-fg-muted">
                        Requested by {mine ? "you" : a.requested_by.full_name} ·{" "}
                        {formatDateTime(a.requested_at)}
                      </p>
                      {a.action === "messaging.send_announcement" && a.entity_id && (
                        <Link
                          href={`/staff/announcements#a-${a.entity_id}`}
                          className="mt-2 inline-block text-sm font-medium text-brand-700 hover:text-brand-900"
                        >
                          Read the announcement
                        </Link>
                      )}
                      {a.request_note && (
                        <p className="mt-2 rounded-lg bg-surface-muted px-3 py-2 text-sm">
                          “{a.request_note}”
                        </p>
                      )}
                      {a.decided_by && (
                        <p className="mt-2 text-sm text-fg-muted">
                          {a.status === "cancelled" ? "Cancelled" : "Decided"} by{" "}
                          {a.decided_by.full_name} · {formatDateTime(a.decided_at)}
                          {a.decision_note && <> · “{a.decision_note}”</>}
                        </p>
                      )}
                    </div>
                    <ApprovalStatusBadge status={a.status} />
                  </div>
                  {a.status === "pending" && (
                    <ApprovalActions
                      approvalId={a.id}
                      canDecide={canDecide && !mine && !aboutMe}
                      canCancel={mine}
                      blockedReason={
                        canDecide && (mine || aboutMe)
                          ? mine
                            ? "You made this request, so someone else must decide it."
                            : "This request affects your account, so someone else must decide it."
                          : null
                      }
                    />
                  )}
                </Card>
              </li>
            );
          })}
        </ul>
      )}
      <Pagination
        page={data.page}
        pageSize={data.page_size}
        total={data.total}
        basePath="/staff/approvals"
        params={{ status }}
      />
    </>
  );
}

// Each page has its own boundary: on navigation between staff pages only the
// page re-renders, so a boundary in the shared layout would not cover it.
export default function ApprovalsPage(props: PageProps<"/staff/approvals">) {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <ApprovalsPageContent {...props} />
    </Suspense>
  );
}
