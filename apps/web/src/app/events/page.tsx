import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";

import { Badge } from "@/components/ui/badge";
import { Card } from "@/components/ui/card";
import { EmptyState, Skeleton } from "@/components/ui/page-header";
import { apiFetch } from "@/lib/api/client";
import type { PublicEventSummary } from "@/lib/api/types";
import { MODE_LABELS } from "@/lib/events";
import { formatDateRange } from "@/lib/format";
import { formatMoney } from "@/lib/money";

export const metadata: Metadata = {
  title: "Events",
  description: "Conferences, workshops and CPD seminars from IIA Uganda.",
};

async function EventList() {
  const events = await apiFetch<PublicEventSummary[]>("/public/events", { cache: "no-store" });
  if (events.length === 0) {
    return <EmptyState title="No upcoming events">New events are announced here and by email.</EmptyState>;
  }
  return (
    <div className="grid gap-6 md:grid-cols-2">
      {events.map((e) => (
        <Link key={e.slug} href={`/events/${e.slug}`} className="group">
          <Card className="h-full overflow-hidden p-0 transition-shadow group-hover:shadow-md">
            {e.banner_url ? (
              // eslint-disable-next-line @next/next/no-img-element -- external banner URL
              <img src={e.banner_url} alt="" className="h-40 w-full object-cover" />
            ) : (
              <div className="h-24 bg-gradient-to-r from-brand-800 to-brand-500" aria-hidden />
            )}
            <div className="space-y-2 p-6">
              <p className="text-sm font-medium text-brand-700">{formatDateRange(e.starts_at, e.ends_at)}</p>
              <h2 className="text-lg font-semibold text-fg group-hover:text-brand-800">{e.title}</h2>
              {e.theme && <p className="text-sm italic text-fg-muted">{e.theme}</p>}
              <p className="text-sm text-fg-muted">
                {e.venue_name ?? MODE_LABELS[e.mode]}
                {e.cpd_hours && ` · ${Number(e.cpd_hours)} CPD hours`}
              </p>
              <div className="flex flex-wrap items-center gap-2 pt-1">
                {e.from_price !== null && (
                  <Badge tone="brand">
                    {Number(e.from_price) === 0 ? "Free" : `From ${formatMoney(e.from_price, e.currency)}`}
                  </Badge>
                )}
                {e.registration_open ? (
                  <Badge tone="success">Registration open</Badge>
                ) : (
                  <Badge>{e.registration_closed_reason ?? "Registration closed"}</Badge>
                )}
                {e.places_left !== null && e.places_left <= 20 && e.places_left > 0 && (
                  <Badge tone="warning">{e.places_left} places left</Badge>
                )}
              </div>
            </div>
          </Card>
        </Link>
      ))}
    </div>
  );
}

export default function EventsPage() {
  return (
    <div className="mx-auto max-w-6xl px-6 py-12">
      <h1 className="text-3xl font-semibold tracking-tight text-brand-900">Events</h1>
      <p className="mt-2 max-w-2xl text-fg-muted">
        Conferences, workshops and CPD seminars. IIA Uganda members in good standing pay member rates.
      </p>
      <div className="mt-8">
        <Suspense fallback={<Skeleton rows={3} />}>
          <EventList />
        </Suspense>
      </div>
    </div>
  );
}
