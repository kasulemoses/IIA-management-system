import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { Suspense } from "react";

import { Badge } from "@/components/ui/badge";
import { buttonClasses } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { NoAccess, PageHeader } from "@/components/ui/page-header";
import { ApiError } from "@/lib/api/errors";
import { serverFetch } from "@/lib/api/server";
import type { EventCertificates, EventRecord } from "@/lib/api/types";
import { can, requireStaff } from "@/lib/auth/session";
import { MODE_LABELS } from "@/lib/events";
import { formatDateRange, formatDateTime } from "@/lib/format";
import { formatMoney } from "@/lib/money";

import { PageSkeleton } from "../../page-skeleton";
import { EventStatusBadge } from "../../status-badges";
import { CertificatesCard } from "./certificates-card";
import { CheckInCard } from "./checkin-card";
import { EventActions } from "./event-actions";
import { ProgrammeSection, SpeakersSection, SponsorsSection, TicketsSection } from "./sections";

export const metadata: Metadata = { title: "Event" };

async function EventContent(props: PageProps<"/staff/events/[id]">) {
  const me = await requireStaff();
  if (!can(me, "events.read")) return <NoAccess />;
  const { id } = await props.params;
  let e: EventRecord;
  try {
    e = await serverFetch<EventRecord>(`/events/${id}`);
  } catch (error) {
    if (error instanceof ApiError && [404, 422].includes(error.status)) notFound();
    throw error;
  }
  const manage = can(me, "events.manage") && e.status !== "cancelled";
  const certificates =
    e.status === "draft" || e.status === "cancelled"
      ? null
      : await serverFetch<EventCertificates>(`/events/${e.id}/certificates`).catch(() => null);
  const stats = e.stats;

  return (
    <>
      <p className="mb-2 text-sm">
        <Link href="/staff/events" className="text-brand-700 hover:underline">
          ← Events
        </Link>
      </p>
      <PageHeader
        title={e.title}
        description={
          <span className="flex flex-wrap items-center gap-2">
            <EventStatusBadge status={e.status} />
            {e.visibility === "unlisted" && <Badge>Invitation only</Badge>}
            <span>{formatDateRange(e.starts_at, e.ends_at)}</span>
            <span>· {e.venue_name ?? MODE_LABELS[e.mode]}</span>
          </span>
        }
        actions={
          <>
            {e.status !== "draft" && (
              <a href={`/events/${e.slug}`} target="_blank" rel="noreferrer" className={buttonClasses("secondary")}>
                Public page
              </a>
            )}
            <Link href={`/staff/events/${e.id}/registrations`} className={buttonClasses("secondary")}>
              Registrations
            </Link>
            {manage && (
              <Link href={`/staff/events/${e.id}/edit`} className={buttonClasses("secondary")}>
                Edit details
              </Link>
            )}
          </>
        }
      />

      {e.cancelled_reason && (
        <p className="mb-4 rounded-lg bg-danger-50 px-4 py-2 text-sm text-danger-700">Cancelled: {e.cancelled_reason}</p>
      )}

      <div className="mb-6 grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {[
          ["Places taken", `${stats?.places_taken ?? 0}${e.capacity ? ` / ${e.capacity}` : ""}`],
          ["Confirmed (paid or free)", String(stats?.confirmed ?? 0)],
          ["Awaiting payment", String(stats?.pending_payment ?? 0)],
          ["Expected income", formatMoney(stats?.expected_income ?? 0)],
        ].map(([label, value]) => (
          <Card key={label} className="p-4">
            <p className="text-xs text-fg-muted">{label}</p>
            <p className="mt-1 text-2xl font-semibold text-brand-800">{value}</p>
          </Card>
        ))}
      </div>

      <div className="grid gap-6 xl:grid-cols-3">
        <div className="min-w-0 space-y-8 xl:col-span-2">
          <TicketsSection event={e} manage={manage} />
          <ProgrammeSection event={e} manage={manage} />
          <SpeakersSection event={e} manage={manage} />
          <SponsorsSection event={e} manage={manage} />
        </div>
        <div className="space-y-6">
          {can(me, "events.manage") && <EventActions event={e} />}
          {e.status !== "draft" && (
            <CheckInCard event={e} canScan={can(me, "checkin.scan")} canManage={can(me, "events.manage")} />
          )}
          {certificates && <CertificatesCard eventId={e.id} data={certificates} canManage={can(me, "events.manage")} />}
          <Card>
            <dl className="space-y-2 text-sm">
              {[
                ["Registration", e.registration_open ? "Open" : (e.registration_closed_reason ?? "Closed")],
                ["Deadline", e.registration_closes_at ? formatDateTime(e.registration_closes_at) : "Until it ends"],
                ["CPD hours", e.cpd_hours ? String(Number(e.cpd_hours)) : "—"],
                ["Online link", e.online_url ? "Set (private)" : "—"],
                ["Contact", [e.contact_name, e.contact_email].filter(Boolean).join(" · ") || "—"],
                ["Public link", `/events/${e.slug}`],
              ].map(([k, val]) => (
                <div key={k} className="flex justify-between gap-4">
                  <dt className="text-fg-muted">{k}</dt>
                  <dd className="break-all text-right">{val}</dd>
                </div>
              ))}
            </dl>
          </Card>
        </div>
      </div>
    </>
  );
}

export default function EventPage(props: PageProps<"/staff/events/[id]">) {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <EventContent {...props} />
    </Suspense>
  );
}
