"use client";

import Link from "next/link";
import { useState } from "react";

import { Alert } from "@/components/ui/alert";
import { Button, buttonClasses } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import { apiFetch } from "@/lib/api/client";
import type { EventRecord } from "@/lib/api/types";

import { useMutation } from "../../use-mutation";

export function CheckInCard({
  event,
  canScan,
  canManage,
}: {
  event: EventRecord;
  canScan: boolean;
  canManage: boolean;
}) {
  const { run, pending, error } = useMutation();
  const [sent, setSent] = useState<string | null>(null);
  const inPerson = event.mode !== "online";
  const live = event.status === "published" || event.status === "closed";

  return (
    <Card>
      <CardTitle>Tickets &amp; check-in</CardTitle>
      <div className="mt-4 space-y-2">
        {error && <Alert tone="danger">{error}</Alert>}
        {sent && <Alert tone="success">{sent}</Alert>}
        {inPerson && canScan && live && (
          <>
            <Link href={`/staff/checkin/${event.id}`} className={buttonClasses("primary") + " w-full"}>
              Open check-in desk
            </Link>
            <Link href={`/staff/events/${event.id}/checkin`} className={buttonClasses("secondary") + " w-full"}>
              Live check-in
            </Link>
          </>
        )}
        <Link href={`/staff/events/${event.id}/attendance`} className={buttonClasses("secondary") + " w-full"}>
          Attendance
        </Link>
        {inPerson && canScan && (
          <a
            href={`/api/v1/events/${event.id}/badges.pdf`}
            target="_blank"
            rel="noreferrer"
            className={buttonClasses("secondary") + " w-full"}
          >
            Print badges (PDF)
          </a>
        )}
        {canManage && live && (
          <>
            <Button
              variant="secondary"
              className="w-full"
              disabled={pending}
              onClick={async () => {
                setSent(null);
                const out = await run(() =>
                  apiFetch<{ registrations: number; emails: number }>(`/events/${event.id}/send-tickets`, {
                    method: "POST",
                  }),
                );
                if (out) {
                  setSent(
                    out.registrations
                      ? `Sent ${out.emails} emails for ${out.registrations} bookings.`
                      : "Every confirmed booking already has its tickets.",
                  );
                }
              }}
            >
              Email unsent tickets
            </Button>
            <p className="text-xs text-fg-muted">
              Tickets go out automatically when a booking is confirmed. Use this to catch any that were missed.
            </p>
          </>
        )}
      </div>
    </Card>
  );
}
