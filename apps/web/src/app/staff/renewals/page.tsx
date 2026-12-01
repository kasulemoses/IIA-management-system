import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";

import { Card, CardDescription, CardTitle } from "@/components/ui/card";
import { NoAccess, PageHeader } from "@/components/ui/page-header";
import { Table, Td, Th } from "@/components/ui/table";
import { serverFetch } from "@/lib/api/server";
import type { DueReminder, RenewalOverview } from "@/lib/api/types";
import { can, requireStaff } from "@/lib/auth/session";
import { formatDate } from "@/lib/format";

import { PageSkeleton } from "../page-skeleton";
import { BulkBilling, SendReminders } from "./renewal-actions";

export const metadata: Metadata = { title: "Renewals" };

function describeDays(days: number[]): string {
  return days
    .map((d) => (d > 0 ? `${d} days before` : d === 0 ? "on the day" : `${-d} days after`))
    .join(", ");
}

async function RenewalsContent() {
  const me = await requireStaff();
  if (!can(me, "members.read")) return <NoAccess />;
  const current = await serverFetch<RenewalOverview>("/renewals/overview");
  const [next, due] = await Promise.all([
    serverFetch<RenewalOverview>(`/renewals/overview?year_start=${current.next_year.start}`),
    serverFetch<DueReminder[]>("/renewals/reminders"),
  ]);
  const canBill = can(me, "members.manage", "billing.invoices.manage");

  return (
    <>
      <PageHeader
        title="Renewals"
        description={`The membership year runs ${formatDate(current.year.start)} – ${formatDate(current.year.end)}. Members stay in good standing during the grace period after it ends.`}
      />
      <div className="grid gap-4 md:grid-cols-2">
        {[current, next].map((o) => (
          <Card key={o.year.label}>
            <CardTitle>{o.year.label}</CardTitle>
            <dl className="mt-3 grid grid-cols-2 gap-3 text-sm">
              {[
                ["Paid", o.paid],
                ["Invoiced, not paid", o.invoiced_unpaid],
                ["Due, not billed yet", o.not_billed],
                ["Without a category", o.no_category],
              ].map(([label, value]) => (
                <div key={label}>
                  <dt className="text-xs text-fg-muted">{label}</dt>
                  <dd className="text-2xl font-semibold text-brand-800">{value}</dd>
                </div>
              ))}
            </dl>
          </Card>
        ))}
      </div>

      {canBill && (
        <Card className="mt-6">
          <CardTitle>Bill a membership year</CardTitle>
          <CardDescription>
            Creates and emails each member&apos;s subscription invoice. Members whose membership lapsed more than the
            set number of years ago also get the reactivation fee.
          </CardDescription>
          <div className="mt-4">
            <BulkBilling years={[current.year, current.next_year]} />
          </div>
        </Card>
      )}

      <Card className="mt-6">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <CardTitle>Renewal reminders</CardTitle>
            <CardDescription>
              Emailed {describeDays(current.reminder_days)} the end of each member&apos;s paid year.{" "}
              {can(me, "settings.manage") && (
                <Link href="/staff/settings" className="text-brand-700 hover:underline">
                  Change the schedule
                </Link>
              )}
            </CardDescription>
          </div>
          {can(me, "members.manage") && due.length > 0 && <SendReminders count={due.length} />}
        </div>
        {due.length === 0 ? (
          <p className="mt-4 text-sm text-fg-muted">No reminders are due today.</p>
        ) : (
          <div className="mt-4">
            <Table>
              <thead>
                <tr>
                  <Th>Member</Th>
                  <Th>Paid up to</Th>
                  <Th>Reminder</Th>
                </tr>
              </thead>
              <tbody>
                {due.map((r) => (
                  <tr key={r.member_id}>
                    <Td>
                      <Link href={`/staff/members/${r.member_id}`} className="font-medium text-brand-700 hover:underline">
                        {r.member_name}
                      </Link>
                      <span className="block text-xs text-fg-muted">{r.email}</span>
                    </Td>
                    <Td className="text-sm">{formatDate(r.paid_through)}</Td>
                    <Td className="text-sm">{r.when}</Td>
                  </tr>
                ))}
              </tbody>
            </Table>
          </div>
        )}
        <p className="mt-4 text-xs text-fg-muted">
          Reminders also go out automatically each day when the scheduled job is set up (see the deployment guide).
          Each reminder is sent once.
        </p>
      </Card>
    </>
  );
}

export default function RenewalsPage() {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <RenewalsContent />
    </Suspense>
  );
}
