import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { Suspense } from "react";

import { Conversation } from "@/components/support-thread";
import { Badge } from "@/components/ui/badge";
import { NoAccess, PageHeader } from "@/components/ui/page-header";
import { ApiError } from "@/lib/api/errors";
import { serverFetch } from "@/lib/api/server";
import type { SupportThread } from "@/lib/api/types";
import { can, requireStaff } from "@/lib/auth/session";
import { formatDateTime } from "@/lib/format";

import { CATEGORY_LABELS } from "../../../portal/support/labels";
import { PageSkeleton } from "../../page-skeleton";
import { StaffReply } from "./staff-reply";

export const metadata: Metadata = { title: "Support request" };

async function ThreadContent(props: PageProps<"/staff/support/[id]">) {
  const me = await requireStaff();
  if (!can(me, "support.manage")) return <NoAccess />;
  const { id } = await props.params;
  let t: SupportThread;
  try {
    t = await serverFetch<SupportThread>(`/support-requests/${id}`);
  } catch (error) {
    if (error instanceof ApiError && [404, 422].includes(error.status)) notFound();
    throw error;
  }
  return (
    <>
      <p className="mb-2 text-sm">
        <Link href="/staff/support" className="text-brand-700 hover:underline">
          ← Support requests
        </Link>
      </p>
      <PageHeader
        title={t.subject}
        description={
          <>
            {t.reference} · {CATEGORY_LABELS[t.category]} · from{" "}
            {can(me, "members.read") ? (
              <Link href={`/staff/members/${t.member_id}`} className="text-brand-700 hover:underline">
                {t.member_name}
              </Link>
            ) : (
              t.member_name
            )}
            {" · "}
            <Badge tone={t.status === "open" ? "warning" : t.status === "answered" ? "brand" : "neutral"}>
              {t.status === "open" ? "Needs a reply" : t.status === "answered" ? "Waiting for member" : "Closed"}
            </Badge>
            {t.closed_at && ` ${formatDateTime(t.closed_at)}`}
          </>
        }
      />
      <div className="max-w-3xl space-y-6">
        <Conversation messages={t.messages} mine="staff" />
        <StaffReply id={t.id} status={t.status} />
      </div>
    </>
  );
}

export default function StaffThreadPage(props: PageProps<"/staff/support/[id]">) {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <ThreadContent {...props} />
    </Suspense>
  );
}
