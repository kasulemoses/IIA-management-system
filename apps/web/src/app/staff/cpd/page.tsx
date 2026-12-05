import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";

import { Badge } from "@/components/ui/badge";
import { buttonClasses } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { EmptyState, NoAccess, PageHeader } from "@/components/ui/page-header";
import { Table, Td, Th } from "@/components/ui/table";
import { serverFetch } from "@/lib/api/server";
import type { CpdStatus, CpdSubmission } from "@/lib/api/types";
import { can, requireStaff } from "@/lib/auth/session";
import { cn } from "@/lib/cn";
import { formatDate } from "@/lib/format";

import { CPD_STATUS, activityLabel, hours } from "../../portal/cpd/labels";
import { PageSkeleton } from "../page-skeleton";
import { ReviewActions } from "./review-actions";

export const metadata: Metadata = { title: "CPD submissions" };

const TABS: { status: CpdStatus; label: string }[] = [
  { status: "pending", label: "Waiting for review" },
  { status: "approved", label: "Approved" },
  { status: "rejected", label: "Not accepted" },
];

async function CpdContent(props: PageProps<"/staff/cpd">) {
  const me = await requireStaff();
  if (!can(me, "cpd.manage")) return <NoAccess />;
  const sp = await props.searchParams;
  const asked = Array.isArray(sp.status) ? sp.status[0] : sp.status;
  const status = TABS.find((t) => t.status === asked)?.status ?? "pending";
  const rows = await serverFetch<CpdSubmission[]>(`/cpd/submissions?status=${status}`);

  return (
    <>
      <PageHeader
        title="CPD submissions"
        description="Hours members claim for learning outside IIA Uganda events. IIA Uganda events are credited automatically after the event."
        actions={
          can(me, "reports.read") && can(me, "members.read") ? (
            <Link href="/staff/reports/cpd" className={buttonClasses("secondary")}>
              CPD compliance report
            </Link>
          ) : undefined
        }
      />
      <nav aria-label="Submission status" className="mb-4 flex flex-wrap gap-2">
        {TABS.map((t) => (
          <Link
            key={t.status}
            href={t.status === "pending" ? "/staff/cpd" : `/staff/cpd?status=${t.status}`}
            aria-current={t.status === status ? "page" : undefined}
            className={cn(
              "rounded-full px-3 py-1 text-sm font-medium",
              t.status === status ? "bg-brand-600 text-white" : "bg-surface-muted text-fg-muted hover:text-fg",
            )}
          >
            {t.label}
          </Link>
        ))}
      </nav>
      {rows.length === 0 ? (
        <EmptyState title={status === "pending" ? "Nothing waiting for review" : "Nothing here yet"}>
          {status === "pending" && "Members' CPD submissions appear here."}
        </EmptyState>
      ) : (
        <Card className="overflow-x-auto p-0">
          <Table>
            <thead>
              <tr>
                <Th>Member</Th>
                <Th>Activity</Th>
                <Th>Date</Th>
                <Th className="text-right">Hours</Th>
                <Th>Evidence</Th>
                <Th>{status === "pending" ? <span className="sr-only">Actions</span> : "Outcome"}</Th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.id}>
                  <Td>
                    <Link href={`/staff/members/${r.member_id}`} className="font-medium text-brand-700 hover:underline">
                      {r.member_name}
                    </Link>
                    {r.membership_number && <p className="text-xs text-fg-muted">{r.membership_number}</p>}
                  </Td>
                  <Td>
                    <p className="font-medium">{r.title}</p>
                    <p className="text-xs text-fg-muted">
                      {activityLabel(r.activity_type)}
                      {r.provider && ` · ${r.provider}`} · sent {formatDate(r.created_at)}
                    </p>
                    {r.description && <p className="mt-1 text-xs text-fg-muted">{r.description}</p>}
                  </Td>
                  <Td className="whitespace-nowrap">{formatDate(r.activity_date)}</Td>
                  <Td className="text-right tabular-nums">
                    {hours(r.hours)}
                    {r.hours_claimed && <span className="block text-xs text-fg-muted">claimed {hours(r.hours_claimed)}</span>}
                  </Td>
                  <Td>
                    {r.has_evidence ? (
                      <a
                        href={`/api/v1/cpd/records/${r.id}/evidence`}
                        target="_blank"
                        rel="noreferrer"
                        className="text-sm font-medium text-brand-700 hover:underline"
                      >
                        Open
                      </a>
                    ) : (
                      "—"
                    )}
                  </Td>
                  <Td>
                    {r.status === "pending" ? (
                      <ReviewActions id={r.id} claimed={r.hours} title={r.title} />
                    ) : (
                      <div>
                        <Badge tone={CPD_STATUS[r.status].tone}>{CPD_STATUS[r.status].label}</Badge>
                        {r.review_note && <p className="mt-1 text-xs text-fg-muted">{r.review_note}</p>}
                      </div>
                    )}
                  </Td>
                </tr>
              ))}
            </tbody>
          </Table>
        </Card>
      )}
    </>
  );
}

export default function CpdPage(props: PageProps<"/staff/cpd">) {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <CpdContent {...props} />
    </Suspense>
  );
}
