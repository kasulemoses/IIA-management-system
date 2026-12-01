import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";

import { buttonClasses } from "@/components/ui/button";
import { EmptyState, NoAccess, PageHeader } from "@/components/ui/page-header";
import { Pagination } from "@/components/ui/pagination";
import { RowLink } from "@/components/ui/row-link";
import { Table, Td, Th } from "@/components/ui/table";
import { serverFetch } from "@/lib/api/server";
import type { EventSummary, Page } from "@/lib/api/types";
import { can, requireStaff } from "@/lib/auth/session";
import { cn } from "@/lib/cn";
import { formatDateRange } from "@/lib/format";
import { formatMoney } from "@/lib/money";

import { PageSkeleton } from "../page-skeleton";
import { EventStatusBadge } from "../status-badges";

export const metadata: Metadata = { title: "Events" };

function first(v: string | string[] | undefined) {
  return Array.isArray(v) ? v[0] : v;
}

async function EventsContent(props: PageProps<"/staff/events">) {
  const me = await requireStaff();
  if (!can(me, "events.read")) return <NoAccess />;
  const sp = await props.searchParams;
  const when = first(sp.when) === "past" ? "past" : "upcoming";
  const page = Number(first(sp.page) ?? "1") || 1;
  const data = await serverFetch<Page<EventSummary>>(
    `/events?upcoming=${when === "upcoming"}&page=${page}&page_size=20`,
  );

  return (
    <>
      <PageHeader
        title="Events"
        actions={
          can(me, "events.manage") && (
            <Link href="/staff/events/new" className={buttonClasses()}>
              New event
            </Link>
          )
        }
      />
      <nav aria-label="Events" className="mb-4 flex gap-2">
        {(["upcoming", "past"] as const).map((w) => (
          <Link
            key={w}
            href={`/staff/events?when=${w}`}
            aria-current={w === when ? "page" : undefined}
            className={cn(
              "rounded-full border px-3 py-1 text-sm capitalize",
              w === when ? "border-brand-700 bg-brand-700 text-white" : "border-border bg-surface text-fg-muted hover:text-fg",
            )}
          >
            {w}
          </Link>
        ))}
      </nav>
      {data.items.length === 0 ? (
        <EmptyState title={when === "upcoming" ? "No upcoming events" : "No past events"} />
      ) : (
        <Table>
          <thead>
            <tr>
              <Th>Event</Th>
              <Th>When</Th>
              <Th>Status</Th>
              <Th className="text-right">Registered</Th>
              <Th className="text-right">Paid</Th>
              <Th className="text-right">Expected income</Th>
            </tr>
          </thead>
          <tbody>
            {data.items.map((e) => (
              <RowLink key={e.id} href={`/staff/events/${e.id}`}>
                <Td>
                  <Link href={`/staff/events/${e.id}`} className="font-medium text-brand-800 hover:underline">
                    {e.title}
                  </Link>
                  <p className="text-xs text-fg-muted">{e.venue_name ?? (e.mode === "online" ? "Online" : "")}</p>
                </Td>
                <Td className="whitespace-nowrap text-sm">{formatDateRange(e.starts_at, e.ends_at)}</Td>
                <Td>
                  <EventStatusBadge status={e.status} />
                </Td>
                <Td className="text-right">
                  {e.stats?.places_taken ?? 0}
                  {e.capacity ? <span className="text-fg-muted"> / {e.capacity}</span> : null}
                </Td>
                <Td className="text-right">{e.stats?.confirmed ?? 0}</Td>
                <Td className="whitespace-nowrap text-right">{formatMoney(e.stats?.expected_income ?? 0)}</Td>
              </RowLink>
            ))}
          </tbody>
        </Table>
      )}
      <Pagination page={data.page} pageSize={data.page_size} total={data.total} basePath="/staff/events" params={{ when }} />
    </>
  );
}

export default function EventsPage(props: PageProps<"/staff/events">) {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <EventsContent {...props} />
    </Suspense>
  );
}
