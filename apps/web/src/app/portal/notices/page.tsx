import type { Metadata } from "next";
import { Suspense } from "react";

import { Badge } from "@/components/ui/badge";
import { Card } from "@/components/ui/card";
import { EmptyState, PageHeader } from "@/components/ui/page-header";
import { serverFetch } from "@/lib/api/server";
import type { Notice } from "@/lib/api/types";
import { requireMember } from "@/lib/auth/session";
import { formatDate } from "@/lib/format";

import { PageSkeleton } from "../../staff/page-skeleton";
import { MarkRead } from "./mark-read";

export const metadata: Metadata = { title: "Notices" };

async function NoticesContent() {
  await requireMember();
  const notices = await serverFetch<Notice[]>("/portal/notices");
  const unread = notices.filter((n) => !n.is_read).map((n) => n.id);
  return (
    <>
      <PageHeader title="Notices" description="News and announcements from the Institute." />
      <MarkRead ids={unread} />
      {notices.length === 0 ? (
        <EmptyState title="No notices at the moment" />
      ) : (
        <div className="space-y-4">
          {notices.map((n) => (
            <Card key={n.id}>
              <article>
                <div className="flex flex-wrap items-center gap-2">
                  <h2 className="font-semibold">{n.title}</h2>
                  {n.pinned && <Badge tone="brand">Pinned</Badge>}
                  {!n.is_read && <Badge tone="success">New</Badge>}
                </div>
                <p className="text-xs text-fg-muted">{formatDate(n.published_at)}</p>
                <p className="mt-3 text-sm whitespace-pre-line">{n.body}</p>
              </article>
            </Card>
          ))}
        </div>
      )}
    </>
  );
}

export default function NoticesPage() {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <NoticesContent />
    </Suspense>
  );
}
