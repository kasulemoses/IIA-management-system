"use client";

import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import { apiFetch } from "@/lib/api/client";
import type { EventRecord } from "@/lib/api/types";

import { useMutation } from "../../use-mutation";

export function EventActions({ event }: { event: EventRecord }) {
  const { run, pending, error } = useMutation();
  const base = `/events/${event.id}`;
  if (event.status === "cancelled") return null;
  const sellable = event.ticket_types.some((t) => t.is_active && t.audience !== "complimentary");

  return (
    <Card>
      <CardTitle>Status</CardTitle>
      <div className="mt-4 space-y-2">
        {error && <Alert tone="danger">{error}</Alert>}
        {(event.status === "draft" || event.status === "closed") && (
          <>
            <Button className="w-full" disabled={pending || !sellable} onClick={() => run(() => apiFetch(`${base}/publish`, { method: "POST" }))}>
              {event.status === "draft" ? "Publish" : "Reopen registration"}
            </Button>
            {!sellable && <p className="text-xs text-fg-muted">Add a ticket type first.</p>}
          </>
        )}
        {event.status === "published" && (
          <Button
            variant="secondary"
            className="w-full"
            disabled={pending}
            onClick={() => {
              if (window.confirm("Close registration? The event stays visible.")) {
                void run(() => apiFetch(`${base}/close`, { method: "POST" }));
              }
            }}
          >
            Close registration
          </Button>
        )}
        <Button
          variant="danger"
          className="w-full"
          disabled={pending}
          onClick={() => {
            const reason = window.prompt("Why is the event being cancelled? (Registrants are not emailed automatically yet.)");
            if (reason && reason.trim().length >= 3) {
              void run(() => apiFetch(`${base}/cancel`, { method: "POST", json: { reason } }));
            }
          }}
        >
          Cancel event
        </Button>
      </div>
    </Card>
  );
}
