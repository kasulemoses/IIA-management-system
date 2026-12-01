import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { Suspense } from "react";

import { Badge } from "@/components/ui/badge";
import { buttonClasses } from "@/components/ui/button";
import { EmptyState, NoAccess, PageHeader } from "@/components/ui/page-header";
import { Table, Td, Th } from "@/components/ui/table";
import { ApiError } from "@/lib/api/errors";
import { serverFetch } from "@/lib/api/server";
import type { AttendanceRow, EventRecord } from "@/lib/api/types";
import { can, requireStaff } from "@/lib/auth/session";
import { formatTime, kampalaDayKey } from "@/lib/format";

import { PageSkeleton } from "../../../page-skeleton";

export const metadata: Metadata = { title: "Attendance" };

function eventDays(e: EventRecord): string[] {
  const days: string[] = [];
  const last = kampalaDayKey(e.ends_at);
  for (let d = kampalaDayKey(e.starts_at); d <= last; ) {
    days.push(d);
    const next = new Date(`${d}T12:00:00+03:00`);
    next.setUTCDate(next.getUTCDate() + 1);
    d = kampalaDayKey(next.toISOString());
  }
  return days;
}

function shortDay(day: string): string {
  return new Date(`${day}T12:00:00+03:00`).toLocaleDateString("en-GB", {
    timeZone: "Africa/Kampala",
    weekday: "short",
    day: "numeric",
  });
}

async function AttendanceContent(props: PageProps<"/staff/events/[id]/attendance">) {
  const me = await requireStaff();
  if (!can(me, "events.read")) return <NoAccess />;
  const { id } = await props.params;
  let event: EventRecord;
  let rows: AttendanceRow[];
  try {
    [event, rows] = await Promise.all([
      serverFetch<EventRecord>(`/events/${id}`),
      serverFetch<AttendanceRow[]>(`/events/${id}/attendance`),
    ]);
  } catch (error) {
    if (error instanceof ApiError && [404, 422].includes(error.status)) notFound();
    throw error;
  }
  const days = eventDays(event);
  const attended = rows.filter((r) => r.days.length > 0).length;

  return (
    <>
      <p className="mb-2 text-sm">
        <Link href={`/staff/events/${id}`} className="text-brand-700 hover:underline">
          ← {event.title}
        </Link>
      </p>
      <PageHeader
        title="Attendance"
        description={`${attended} of ${rows.length} registered attended at least one day. Used for CPD certificates.`}
        actions={
          <a href={`/api/v1/events/${id}/attendance.csv`} className={buttonClasses("secondary")}>
            Download CSV
          </a>
        }
      />
      {rows.length === 0 ? (
        <EmptyState title="No registrations yet" />
      ) : (
        <Table>
          <thead>
            <tr>
              <Th>Attendee</Th>
              <Th>Ticket</Th>
              {days.map((d) => (
                <Th key={d} className="text-center">
                  {shortDay(d)}
                </Th>
              ))}
              <Th>Sessions</Th>
              <Th>First in</Th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.attendee_id}>
                <Td>
                  <span className="font-medium">{r.name}</span>
                  {r.status === "pending_payment" && (
                    <Badge tone="warning" className="ml-2">
                      Unpaid
                    </Badge>
                  )}
                  <span className="block text-xs text-fg-muted">
                    {[r.organisation, r.reference].filter(Boolean).join(" · ")}
                  </span>
                </Td>
                <Td className="text-sm">{r.ticket_type}</Td>
                {days.map((d) => (
                  <Td key={d} className="text-center">
                    {r.days.includes(d) ? (
                      <span className="text-success-700" aria-label="Attended">
                        ✓
                      </span>
                    ) : (
                      <span className="text-fg-muted" aria-label="Absent">
                        –
                      </span>
                    )}
                  </Td>
                ))}
                <Td className="text-sm">{r.sessions.length ? r.sessions.join(", ") : "—"}</Td>
                <Td className="whitespace-nowrap text-sm tabular-nums">
                  {r.first_check_in ? formatTime(r.first_check_in) : "—"}
                </Td>
              </tr>
            ))}
          </tbody>
        </Table>
      )}
    </>
  );
}

export default function AttendancePage(props: PageProps<"/staff/events/[id]/attendance">) {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <AttendanceContent {...props} />
    </Suspense>
  );
}
