import type { Metadata } from "next";
import { Suspense } from "react";

import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { buttonClasses } from "@/components/ui/button";
import { Input, Select } from "@/components/ui/field";
import { EmptyState, NoAccess, PageHeader } from "@/components/ui/page-header";
import { Pagination } from "@/components/ui/pagination";
import { Table, Td, Th } from "@/components/ui/table";
import { serverFetch } from "@/lib/api/server";
import type { DeliverySummary, OutboundMessage, Page } from "@/lib/api/types";
import { can, requireStaff } from "@/lib/auth/session";
import { formatDateTime } from "@/lib/format";

import { PageSkeleton } from "../page-skeleton";
import { CATEGORY_FILTERS, STATUS, categoryLabel } from "./labels";
import { MessageActions } from "./message-actions";

export const metadata: Metadata = { title: "Messages" };

function first(value: string | string[] | undefined): string | undefined {
  return Array.isArray(value) ? value[0] : value;
}

function DeliveryBanner({ summary }: { summary: DeliverySummary }) {
  const notDelivering = [
    !summary.email_delivers && "emails",
    !summary.sms_delivers && "SMS",
  ].filter(Boolean) as string[];
  return (
    <div className="mb-6 space-y-3">
      {notDelivering.length > 0 && (
        <Alert
          tone="warning"
          title={`${notDelivering.join(" and ").replace(/^./, (c) => c.toUpperCase())} ${notDelivering.length === 1 && notDelivering[0] === "SMS" ? "is" : "are"} not being delivered yet`}
        >
          {notDelivering.includes("emails")
            ? "No email service is connected, so emails are only written to the server log. "
            : ""}
          {notDelivering.includes("SMS")
            ? "SMS messages are recorded here but not sent until the SMS provider (Afro SMS) is connected."
            : ""}
        </Alert>
      )}
      {summary.failed > 0 && (
        <Alert tone="danger" title={`${summary.failed} message${summary.failed === 1 ? "" : "s"} could not be sent`}>
          They were tried several times. Check the address, then send again.{" "}
          <a href="/staff/messages?status=failed" className="font-medium underline">
            Show failed messages
          </a>
        </Alert>
      )}
      <p className="text-sm text-fg-muted">
        {summary.sent_last_24h} sent in the last 24 hours · {summary.queued} waiting to be sent
      </p>
    </div>
  );
}

async function MessagesContent(props: PageProps<"/staff/messages">) {
  const me = await requireStaff();
  if (!can(me, "messages.read")) return <NoAccess />;

  const sp = await props.searchParams;
  const status = first(sp.status);
  const channel = first(sp.channel);
  const category = first(sp.category);
  const q = first(sp.q);
  const announcement = first(sp.announcement);
  const page = Number(first(sp.page) ?? "1") || 1;

  const qs = new URLSearchParams({ page: String(page), page_size: "50" });
  if (status) qs.set("status", status);
  if (channel) qs.set("channel", channel);
  if (category) qs.set("category", category);
  if (q) qs.set("q", q);
  if (announcement) qs.set("announcement_id", announcement);
  const [summary, data] = await Promise.all([
    serverFetch<DeliverySummary>("/messaging/summary"),
    serverFetch<Page<OutboundMessage>>(`/messaging/messages?${qs.toString()}`),
  ]);
  const canManage = can(me, "settings.manage");

  return (
    <>
      <PageHeader
        title="Messages"
        description="Every email and SMS the system sends. Failed messages are tried again automatically for several hours."
      />
      <DeliveryBanner summary={summary} />
      {announcement && (
        <p className="mb-3 text-sm">
          Showing one announcement&apos;s messages.{" "}
          <a href="/staff/messages" className="font-medium text-brand-700 hover:text-brand-900">
            Show all
          </a>
        </p>
      )}
      <form className="mb-4 flex flex-wrap gap-2" role="search">
        {announcement && <input type="hidden" name="announcement" value={announcement} />}
        <div className="w-full sm:w-64">
          <Input name="q" defaultValue={q} placeholder="Email, phone or subject" aria-label="Search" />
        </div>
        <div className="w-40">
          <Select name="status" defaultValue={status ?? ""} aria-label="Status">
            <option value="">Any status</option>
            <option value="queued">Waiting</option>
            <option value="sent">Sent</option>
            <option value="failed">Failed</option>
            <option value="cancelled">Cancelled</option>
          </Select>
        </div>
        <div className="w-32">
          <Select name="channel" defaultValue={channel ?? ""} aria-label="Channel">
            <option value="">Email & SMS</option>
            <option value="email">Email</option>
            <option value="sms">SMS</option>
          </Select>
        </div>
        <div className="w-52">
          <Select name="category" defaultValue={category ?? ""} aria-label="Kind">
            {CATEGORY_FILTERS.map((c) => (
              <option key={c.value} value={c.value}>
                {c.label}
              </option>
            ))}
          </Select>
        </div>
        <button type="submit" className={buttonClasses("secondary")}>
          Filter
        </button>
      </form>

      {data.items.length === 0 ? (
        <EmptyState title="No messages match these filters" />
      ) : (
        <Table>
          <thead>
            <tr>
              <Th>Created (Kampala)</Th>
              <Th>To</Th>
              <Th>Message</Th>
              <Th>Status</Th>
              <Th className="text-right">
                <span className="sr-only">Actions</span>
              </Th>
            </tr>
          </thead>
          <tbody>
            {data.items.map((m) => (
              <tr key={m.id}>
                <Td className="whitespace-nowrap text-xs text-fg-muted">{formatDateTime(m.created_at)}</Td>
                <Td className="text-xs">
                  <span className="font-medium uppercase text-fg-muted">{m.channel === "sms" ? "SMS" : "Email"}</span>
                  <br />
                  <span className="break-all">{m.to}</span>
                </Td>
                <Td>
                  <p className="line-clamp-1">{m.subject || "(SMS)"}</p>
                  <p className="text-xs text-fg-muted">{categoryLabel(m.category)}</p>
                </Td>
                <Td>
                  <div className="flex flex-wrap items-center gap-1">
                    <Badge tone={STATUS[m.status].tone}>{STATUS[m.status].label}</Badge>
                    {m.log_only && <Badge tone="warning">Log only</Badge>}
                  </div>
                  <p className="mt-1 text-xs text-fg-muted">
                    {m.status === "sent" && m.sent_at && formatDateTime(m.sent_at)}
                    {m.status === "queued" && m.attempts > 0 && m.next_attempt_at &&
                      `Try ${m.attempts + 1} at ${formatDateTime(m.next_attempt_at)}`}
                    {m.status === "failed" && `After ${m.attempts} tries`}
                  </p>
                  {m.last_error && m.status !== "sent" && (
                    <p className="mt-1 max-w-xs text-xs text-danger-700 line-clamp-2">{m.last_error}</p>
                  )}
                </Td>
                <Td className="text-right">
                  <MessageActions message={m} canManage={canManage} />
                </Td>
              </tr>
            ))}
          </tbody>
        </Table>
      )}
      <Pagination
        page={data.page}
        pageSize={data.page_size}
        total={data.total}
        basePath="/staff/messages"
        params={{ status, channel, category, q, announcement }}
      />
    </>
  );
}

export default function MessagesPage(props: PageProps<"/staff/messages">) {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <MessagesContent {...props} />
    </Suspense>
  );
}
