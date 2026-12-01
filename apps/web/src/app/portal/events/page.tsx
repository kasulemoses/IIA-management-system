import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";

import { buttonClasses } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { EmptyState, PageHeader } from "@/components/ui/page-header";
import { serverFetch } from "@/lib/api/server";
import type { PortalRegistration } from "@/lib/api/types";
import { requireMember } from "@/lib/auth/session";
import { formatDateRange } from "@/lib/format";
import { formatMoney } from "@/lib/money";

import { PageSkeleton } from "../../staff/page-skeleton";
import { RegistrationStatusBadge } from "../../staff/status-badges";

export const metadata: Metadata = { title: "Events & tickets" };

function Booking({ r }: { r: PortalRegistration }) {
  const confirmed = r.status === "confirmed";
  return (
    <Card>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <Link href={`/events/${r.event_slug}`} className="font-semibold text-fg hover:underline">
            {r.event_title}
          </Link>
          <p className="text-sm text-fg-muted">
            {formatDateRange(r.starts_at, r.ends_at)}
            {r.venue && ` · ${r.venue}`}
          </p>
          <p className="mt-1 text-xs text-fg-muted">
            Booking {r.reference}
            {!r.is_booker && " · booked for you by someone else"}
          </p>
        </div>
        <RegistrationStatusBadge status={r.status} />
      </div>

      {r.status === "pending_payment" && (
        <p className="mt-3 rounded-lg bg-warning-50 px-3 py-2 text-sm text-warning-700">
          {r.is_booker
            ? `Your place is held. Pay ${formatMoney(r.total, r.currency)}${r.invoice_number ? ` (invoice ${r.invoice_number})` : ""} to get your tickets.`
            : "Your place is held until whoever booked it pays. Tickets follow once it is paid."}
        </p>
      )}

      {r.tickets.length > 0 && (
        <ul className="mt-4 divide-y divide-border rounded-lg border border-border">
          {r.tickets.map((t) => (
            <li key={t.attendee_id} className="flex flex-wrap items-center justify-between gap-3 px-3 py-2 text-sm">
              <span>
                <span className="font-medium">{t.name}</span>
                <span className="text-fg-muted"> · {t.ticket_type}</span>
              </span>
              {t.code ? (
                <Link href={`/t/${t.code}`} className="font-mono text-xs text-brand-700 hover:underline">
                  Show ticket {t.code.slice(0, 5)}-{t.code.slice(5)}
                </Link>
              ) : (
                <span className="text-xs text-fg-muted">{t.status === "cancelled" ? "Cancelled" : "Ticket after payment"}</span>
              )}
            </li>
          ))}
        </ul>
      )}

      <div className="mt-4 flex flex-wrap gap-2">
        {confirmed && (
          <a
            href={`/api/v1/portal/registrations/${r.id}/tickets.pdf`}
            target="_blank"
            rel="noreferrer"
            className={buttonClasses("secondary", "sm")}
          >
            Download tickets (PDF)
          </a>
        )}
        {r.online_url && (
          <a href={r.online_url} target="_blank" rel="noreferrer" className={buttonClasses("ghost", "sm")}>
            Join online
          </a>
        )}
        {r.invoice_id && (
          <a
            href={`/api/v1/portal/invoices/${r.invoice_id}/pdf`}
            target="_blank"
            rel="noreferrer"
            className={buttonClasses("ghost", "sm")}
          >
            Download invoice
          </a>
        )}
      </div>
    </Card>
  );
}

async function EventsContent() {
  await requireMember();
  const regs = await serverFetch<PortalRegistration[]>("/portal/registrations");
  const upcoming = regs.filter((r) => !r.is_past).reverse();
  const past = regs.filter((r) => r.is_past);
  return (
    <>
      <PageHeader
        title="Events & tickets"
        description="Bookings you made, and places others booked for you."
        actions={
          <Link href="/events" className={buttonClasses("primary")}>
            Browse events
          </Link>
        }
      />
      {regs.length === 0 ? (
        <EmptyState title="No bookings yet">Book an event and your tickets will appear here.</EmptyState>
      ) : (
        <div className="space-y-8">
          {upcoming.length > 0 && (
            <section className="space-y-4">
              <h2 className="text-lg font-semibold">Upcoming</h2>
              {upcoming.map((r) => (
                <Booking key={r.id} r={r} />
              ))}
            </section>
          )}
          {past.length > 0 && (
            <section className="space-y-4">
              <h2 className="text-lg font-semibold">Past events</h2>
              {past.map((r) => (
                <Booking key={r.id} r={r} />
              ))}
            </section>
          )}
        </div>
      )}
    </>
  );
}

export default function EventsPage() {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <EventsContent />
    </Suspense>
  );
}
