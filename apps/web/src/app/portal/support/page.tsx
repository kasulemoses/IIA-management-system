import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";

import { Badge } from "@/components/ui/badge";
import { PageHeader } from "@/components/ui/page-header";
import { Table, Td, Th } from "@/components/ui/table";
import { serverFetch } from "@/lib/api/server";
import type { SupportSummary } from "@/lib/api/types";
import { requireMember } from "@/lib/auth/session";
import { formatDateTime } from "@/lib/format";

import { PageSkeleton } from "../../staff/page-skeleton";
import { CATEGORY_LABELS, SUPPORT_STATUS } from "./labels";
import { NewRequest } from "./new-request";

export const metadata: Metadata = { title: "Help & support" };

async function SupportContent() {
  await requireMember();
  const requests = await serverFetch<SupportSummary[]>("/portal/support");
  return (
    <>
      <PageHeader title="Help & support" description="Ask the secretariat a question. We reply here and by email." />
      <div className="grid gap-6 xl:grid-cols-5">
        <div className="xl:col-span-3">
          <h2 className="mb-3 text-lg font-semibold">Your requests</h2>
          {requests.length === 0 ? (
            <p className="text-sm text-fg-muted">You have not sent any requests yet.</p>
          ) : (
            <Table>
              <thead>
                <tr>
                  <Th>Request</Th>
                  <Th>Status</Th>
                  <Th>Last update</Th>
                </tr>
              </thead>
              <tbody>
                {requests.map((r) => (
                  <tr key={r.id}>
                    <Td>
                      <Link href={`/portal/support/${r.id}`} className="font-medium text-brand-700 hover:underline">
                        {r.subject}
                      </Link>
                      <span className="block text-xs text-fg-muted">
                        {r.reference} · {CATEGORY_LABELS[r.category]}
                      </span>
                    </Td>
                    <Td>
                      <Badge tone={SUPPORT_STATUS[r.status].tone}>{SUPPORT_STATUS[r.status].label}</Badge>
                    </Td>
                    <Td className="whitespace-nowrap text-sm">{formatDateTime(r.last_message_at)}</Td>
                  </tr>
                ))}
              </tbody>
            </Table>
          )}
        </div>
        <div className="xl:col-span-2">
          <NewRequest />
        </div>
      </div>
    </>
  );
}

export default function SupportPage() {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <SupportContent />
    </Suspense>
  );
}
