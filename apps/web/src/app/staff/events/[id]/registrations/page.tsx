import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";

import { buttonClasses } from "@/components/ui/button";
import { Input, Select } from "@/components/ui/field";
import { EmptyState, NoAccess, PageHeader } from "@/components/ui/page-header";
import { Pagination } from "@/components/ui/pagination";
import { serverFetch } from "@/lib/api/server";
import type { EventRecord, Page, RegistrationRecord } from "@/lib/api/types";
import { can, requireStaff } from "@/lib/auth/session";

import { PageSkeleton } from "../../../page-skeleton";
import { RegistrationCard } from "./registration-card";
import { StaffRegistrationForm } from "./staff-registration-form";

export const metadata: Metadata = { title: "Registrations" };

function first(v: string | string[] | undefined) {
  return Array.isArray(v) ? v[0] : v;
}

async function RegistrationsContent(props: PageProps<"/staff/events/[id]/registrations">) {
  const me = await requireStaff();
  if (!can(me, "events.read")) return <NoAccess />;
  const { id } = await props.params;
  const sp = await props.searchParams;
  const q = first(sp.q);
  const status = first(sp.status);
  const page = Number(first(sp.page) ?? "1") || 1;
  const qs = new URLSearchParams({ page: String(page), page_size: "25" });
  if (q) qs.set("q", q);
  if (status) qs.set("status", status);
  const [event, data] = await Promise.all([
    serverFetch<EventRecord>(`/events/${id}`),
    serverFetch<Page<RegistrationRecord>>(`/events/${id}/registrations?${qs.toString()}`),
  ]);
  const canManage = can(me, "events.manage") && event.status !== "cancelled";

  return (
    <>
      <p className="mb-2 text-sm">
        <Link href={`/staff/events/${event.id}`} className="text-brand-700 hover:underline">
          ← {event.title}
        </Link>
      </p>
      <PageHeader
        title="Registrations"
        description={`${event.stats?.places_taken ?? 0} people · ${event.stats?.confirmed ?? 0} confirmed · ${event.stats?.pending_payment ?? 0} awaiting payment`}
        actions={
          <a href={`/api/v1/events/${event.id}/attendees.csv`} className={buttonClasses("secondary")}>
            Export attendees (CSV)
          </a>
        }
      />
      {canManage && <StaffRegistrationForm event={event} />}

      <form className="mb-4 mt-6 flex flex-wrap gap-2" role="search">
        <div className="w-full sm:w-80">
          <Input name="q" defaultValue={q} placeholder="Name, email, reference or ticket code" aria-label="Search registrations" />
        </div>
        <div className="w-48">
          <Select name="status" defaultValue={status ?? ""} aria-label="Status">
            <option value="">All statuses</option>
            <option value="pending_payment">Awaiting payment</option>
            <option value="confirmed">Confirmed</option>
            <option value="cancelled">Cancelled</option>
          </Select>
        </div>
        <button type="submit" className={buttonClasses("secondary")}>
          Filter
        </button>
      </form>

      {data.items.length === 0 ? (
        <EmptyState title="No registrations" />
      ) : (
        <div className="space-y-3">
          {data.items.map((r) => (
            <RegistrationCard key={r.id} registration={r} canManage={canManage} />
          ))}
        </div>
      )}
      <Pagination
        page={data.page}
        pageSize={data.page_size}
        total={data.total}
        basePath={`/staff/events/${event.id}/registrations`}
        params={{ q, status }}
      />
    </>
  );
}

export default function RegistrationsPage(props: PageProps<"/staff/events/[id]/registrations">) {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <RegistrationsContent {...props} />
    </Suspense>
  );
}
