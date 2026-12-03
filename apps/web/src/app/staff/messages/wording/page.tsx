import type { Metadata } from "next";
import { Suspense } from "react";

import { NoAccess, PageHeader } from "@/components/ui/page-header";
import { serverFetch } from "@/lib/api/server";
import type { MessageTemplate } from "@/lib/api/types";
import { can, requireStaff } from "@/lib/auth/session";

import { PageSkeleton } from "../../page-skeleton";
import { TemplateEditor } from "./template-editor";

export const metadata: Metadata = { title: "Message wording" };

async function WordingContent() {
  const me = await requireStaff();
  if (!can(me, "messages.read")) return <NoAccess />;
  const templates = await serverFetch<MessageTemplate[]>("/messaging/templates");
  const canEdit = can(me, "notifications.send");
  return (
    <>
      <PageHeader
        title="Message wording"
        description="The words used in automatic reminders and greetings. Words in {curly brackets} are filled in for each person. Invoices, receipts and password emails keep fixed wording."
      />
      <div className="space-y-4">
        {templates.map((t) => (
          <TemplateEditor key={t.key} template={t} canEdit={canEdit} />
        ))}
      </div>
    </>
  );
}

export default function WordingPage() {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <WordingContent />
    </Suspense>
  );
}
