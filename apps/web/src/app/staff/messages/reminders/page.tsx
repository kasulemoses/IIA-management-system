import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";

import { Alert } from "@/components/ui/alert";
import { Card } from "@/components/ui/card";
import { NoAccess, PageHeader } from "@/components/ui/page-header";
import { Table, Td, Th } from "@/components/ui/table";
import { serverFetch } from "@/lib/api/server";
import type { DailyJobs, Organisation } from "@/lib/api/types";
import { can, requireStaff } from "@/lib/auth/session";
import { formatDate, formatDateTime } from "@/lib/format";

import { PageSkeleton } from "../../page-skeleton";
import { RunNowButton } from "./run-now-button";

export const metadata: Metadata = { title: "Daily reminders" };

function days(list: number[]): string {
  return list.length ? list.join(", ") : "none";
}

async function RemindersContent() {
  const me = await requireStaff();
  if (!can(me, "messages.read")) return <NoAccess />;
  const canManage = can(me, "settings.manage");
  const [jobs, org] = await Promise.all([
    serverFetch<DailyJobs>("/messaging/jobs"),
    canManage ? serverFetch<Organisation>("/settings/organisation").catch(() => null) : null,
  ]);
  const hour = `${String(jobs.daily_hour).padStart(2, "0")}:00`;

  return (
    <>
      <PageHeader
        title="Daily reminders"
        description={`Reminders and greetings are checked once a day from ${hour} Kampala time. Each person gets each reminder once, however often this runs.`}
        actions={canManage ? <RunNowButton /> : undefined}
      />
      {!jobs.worker_running && (
        <Alert tone="warning" className="mb-6" title="The background sender is not running on this server">
          Messages wait in the queue until it runs. This is normal on a test server.
        </Alert>
      )}
      {org && (
        <Card className="mb-6 text-sm">
          <ul className="space-y-1 text-fg-muted">
            <li>
              Renewal reminders: <span className="text-fg">{days(org.renewal_reminder_days)}</span> days before the
              membership year ends
            </li>
            <li>
              Event reminders: <span className="text-fg">{days(org.event_reminder_days)}</span> days before the event
            </li>
            <li>
              Unpaid event bookings:{" "}
              <span className="text-fg">
                {org.event_payment_reminder_every_days > 0
                  ? `every ${org.event_payment_reminder_every_days} days`
                  : "off"}
              </span>
            </li>
            <li>
              Birthday greetings: <span className="text-fg">{org.birthday_greetings ? "on" : "off"}</span>
            </li>
          </ul>
          <Link href="/staff/settings" className="mt-3 inline-block font-medium text-brand-700 hover:text-brand-900">
            Change in Settings
          </Link>
        </Card>
      )}
      <Table>
        <thead>
          <tr>
            <Th>Reminder</Th>
            <Th>Last run</Th>
            <Th>Result</Th>
          </tr>
        </thead>
        <tbody>
          {jobs.jobs.map((j) => (
            <tr key={j.key}>
              <Td className="font-medium">{j.name}</Td>
              <Td className="whitespace-nowrap text-xs text-fg-muted">
                {j.last_finished_at
                  ? formatDateTime(j.last_finished_at)
                  : j.last_run_date
                    ? `${formatDate(j.last_run_date)} (still running or stopped)`
                    : "Not yet"}
              </Td>
              <Td className="text-xs text-fg-muted">{j.last_result ?? "—"}</Td>
            </tr>
          ))}
        </tbody>
      </Table>
    </>
  );
}

export default function RemindersPage() {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <RemindersContent />
    </Suspense>
  );
}
