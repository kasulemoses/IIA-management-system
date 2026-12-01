import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { Suspense } from "react";

import { Badge } from "@/components/ui/badge";
import { PageHeader } from "@/components/ui/page-header";
import { ApiError } from "@/lib/api/errors";
import { serverFetch } from "@/lib/api/server";
import type { SupportThread } from "@/lib/api/types";
import { requireMember } from "@/lib/auth/session";

import { PageSkeleton } from "../../../staff/page-skeleton";
import { Conversation } from "@/components/support-thread";
import { CATEGORY_LABELS, SUPPORT_STATUS } from "../labels";
import { MemberReply } from "./member-reply";

export const metadata: Metadata = { title: "Support request" };

async function ThreadContent(props: PageProps<"/portal/support/[id]">) {
  await requireMember();
  const { id } = await props.params;
  let thread: SupportThread;
  try {
    thread = await serverFetch<SupportThread>(`/portal/support/${id}`);
  } catch (error) {
    if (error instanceof ApiError && [404, 422].includes(error.status)) notFound();
    throw error;
  }
  return (
    <>
      <p className="mb-2 text-sm">
        <Link href="/portal/support" className="text-brand-700 hover:underline">
          ← Help & support
        </Link>
      </p>
      <PageHeader
        title={thread.subject}
        description={
          <span className="flex flex-wrap items-center gap-2">
            <span>
              {thread.reference} · {CATEGORY_LABELS[thread.category]}
            </span>
            <Badge tone={SUPPORT_STATUS[thread.status].tone}>{SUPPORT_STATUS[thread.status].label}</Badge>
          </span>
        }
      />
      <div className="max-w-3xl space-y-6">
        <Conversation messages={thread.messages} mine="member" />
        <MemberReply id={thread.id} closed={thread.status === "closed"} />
      </div>
    </>
  );
}

export default function ThreadPage(props: PageProps<"/portal/support/[id]">) {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <ThreadContent {...props} />
    </Suspense>
  );
}
