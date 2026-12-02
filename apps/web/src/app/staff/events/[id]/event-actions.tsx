"use client";

import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import { useConfirm } from "@/components/ui/confirm";
import { apiFetch } from "@/lib/api/client";
import type { EventRecord } from "@/lib/api/types";

import { useMutation } from "../../use-mutation";

export function EventActions({ event }: { event: EventRecord }) {
  const { run, pending, error } = useMutation();
  const { confirm, prompt } = useConfirm();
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
            <Button className="w-full" disabled={pending || !sellable} onClick={async () => {
                const ok = await confirm({
                  title: event.status === "draft" ? `Publish ${event.title}?` : "Reopen registration?",
                  message:
                    event.status === "draft"
                      ? `It ${event.visibility === "public" ? "appears on the website's events page" : "can be opened by anyone with the link"} and registration opens.`
                      : "People can register again.",
                  confirmLabel: event.status === "draft" ? "Publish event" : "Reopen registration",
                });
                if (ok) void run(() => apiFetch(`${base}/publish`, { method: "POST" }));
              }}>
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
            onClick={async () => {
              const ok = await confirm({
                title: "Close registration?",
                message: "Nobody else can register. The event stays visible on the website.",
                confirmLabel: "Close registration",
              });
              if (ok) void run(() => apiFetch(`${base}/close`, { method: "POST" }));
            }}
          >
            Close registration
          </Button>
        )}
        <Button
          variant="danger"
          className="w-full"
          disabled={pending}
          onClick={async () => {
            const reason = await prompt({
              title: `Cancel ${event.title}?`,
              message: "Registration stops and the event is marked cancelled. Registrants are not emailed automatically yet.",
              label: "Reason",
              minLength: 3,
              multiline: true,
              confirmLabel: "Cancel the event",
              cancelLabel: "Keep the event",
              tone: "danger",
            });
            if (reason) void run(() => apiFetch(`${base}/cancel`, { method: "POST", json: { reason } }));
          }}
        >
          Cancel event
        </Button>
      </div>
    </Card>
  );
}
