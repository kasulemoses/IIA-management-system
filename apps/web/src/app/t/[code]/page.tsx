import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { Suspense } from "react";

import { Badge } from "@/components/ui/badge";
import { buttonClasses } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/page-header";
import { apiFetch } from "@/lib/api/client";
import { ApiError } from "@/lib/api/errors";
import type { PublicTicketView } from "@/lib/api/types";
import { MODE_LABELS } from "@/lib/events";
import { formatDateRange } from "@/lib/format";

// Ticket links are private: keep them out of search engines and link previews.
export const metadata: Metadata = { title: "Your ticket", robots: { index: false, follow: false } };

async function loadTicket(code: string): Promise<PublicTicketView> {
  try {
    return await apiFetch<PublicTicketView>(`/public/tickets/${encodeURIComponent(code)}`, { cache: "no-store" });
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) notFound();
    throw error;
  }
}

async function Ticket({ params }: { params: Promise<{ code: string }> }) {
  const { code } = await params;
  const t = await loadTicket(code);
  const confirmed = t.status === "confirmed";
  const path = `/api/v1/public/tickets/${t.code}`;

  return (
    <div className="mx-auto max-w-md px-4 py-8">
      <div className="overflow-hidden rounded-card border border-border bg-surface shadow-sm">
        <div className="bg-brand-800 px-6 py-4 text-white">
          <p className="text-xs uppercase tracking-wide text-white/80">IIA Uganda · Event ticket</p>
          <h1 className="mt-1 text-xl font-semibold">{t.event_title}</h1>
          <p className="mt-1 text-sm text-white/90">{formatDateRange(t.starts_at, t.ends_at)}</p>
          <p className="text-sm text-white/90">{t.venue_name ?? MODE_LABELS[t.mode]}</p>
        </div>
        <div className="space-y-4 px-6 py-6 text-center">
          {confirmed ? (
            <>
              {/* eslint-disable-next-line @next/next/no-img-element -- SVG from the API, already sized */}
              <img src={`${path}/qr.svg`} alt={`QR code for ticket ${t.display_code}`} className="mx-auto size-60" />
              <p className="font-mono text-lg font-semibold tracking-wider">{t.display_code}</p>
            </>
          ) : t.status === "pending_payment" ? (
            <p className="rounded-lg bg-warning-50 px-4 py-6 text-sm text-warning-700">
              This ticket becomes valid once payment for booking {t.reference} is received. We&apos;ll email it to you
              then.
            </p>
          ) : (
            <p className="rounded-lg bg-danger-50 px-4 py-6 text-sm text-danger-700">
              This registration was cancelled, so the ticket is not valid.
            </p>
          )}
          <dl className="space-y-1 text-left text-sm">
            {[
              ["Attendee", t.attendee_name],
              ["Organisation", t.organisation ?? "—"],
              ["Ticket", t.ticket_type],
              ["Booking", t.reference],
            ].map(([k, v]) => (
              <div key={k} className="flex justify-between gap-4">
                <dt className="text-fg-muted">{k}</dt>
                <dd className="text-right font-medium">{v}</dd>
              </div>
            ))}
            <div className="flex justify-between gap-4">
              <dt className="text-fg-muted">Status</dt>
              <dd>
                <Badge tone={confirmed ? "success" : t.status === "cancelled" ? "danger" : "warning"}>
                  {confirmed ? "Valid" : t.status === "cancelled" ? "Cancelled" : "Awaiting payment"}
                </Badge>
              </dd>
            </div>
          </dl>
          {confirmed && t.online_url && (
            <a href={t.online_url} className={`${buttonClasses("primary")} w-full`} rel="noreferrer" target="_blank">
              Join online
            </a>
          )}
          {confirmed && (
            <a href={`${path}/ticket.pdf`} className={`${buttonClasses("secondary")} w-full`}>
              Download PDF
            </a>
          )}
          {t.map_url && (
            <a href={t.map_url} target="_blank" rel="noreferrer" className="block text-sm text-brand-700 hover:underline">
              Directions to the venue
            </a>
          )}
        </div>
      </div>
      <p className="mt-4 text-center text-xs text-fg-muted">
        {confirmed && "Show this QR code at the registration desk. Each ticket admits one person. "}
        <Link href={`/events/${t.event_slug}`} className="text-brand-700 hover:underline">
          Event details
        </Link>
      </p>
    </div>
  );
}

export default function TicketPage(props: PageProps<"/t/[code]">) {
  return (
    <Suspense
      fallback={
        <div className="mx-auto max-w-md px-4 py-8">
          <Skeleton rows={6} />
        </div>
      }
    >
      <Ticket params={props.params} />
    </Suspense>
  );
}
