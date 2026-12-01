"use client";

import { useState, type FormEvent } from "react";

import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardDescription, CardTitle } from "@/components/ui/card";
import { Field, Input, Select } from "@/components/ui/field";
import { apiFetch } from "@/lib/api/client";
import type { EventRecord, RegistrationRecord } from "@/lib/api/types";
import { AUDIENCE_LABELS } from "@/lib/events";
import { formatMoney } from "@/lib/money";

import { useMutation } from "../../../use-mutation";

export function StaffRegistrationForm({ event }: { event: EventRecord }) {
  const [open, setOpen] = useState(false);
  const [done, setDone] = useState<RegistrationRecord | null>(null);
  const { run, pending, error } = useMutation();
  const tickets = event.ticket_types.filter((t) => t.is_active);

  async function onSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const formEl = e.currentTarget;
    const f = new FormData(formEl);
    const text = (k: string) => String(f.get(k) ?? "").trim() || null;
    const result = await run(() =>
      apiFetch<RegistrationRecord>(`/events/${event.id}/registrations`, {
        method: "POST",
        json: {
          source: f.get("source"),
          booker_name: text("booker_name") ?? text("full_name"),
          booker_email: text("booker_email") ?? text("email"),
          booker_phone: text("phone"),
          notes: text("notes"),
          attendees: [
            {
              ticket_type_id: f.get("ticket_type_id"),
              full_name: text("full_name"),
              email: text("email"),
              phone: text("phone"),
              organisation: text("organisation"),
              membership_ref: text("membership_ref"),
            },
          ],
        },
      }),
    );
    if (result) {
      setDone(result);
      formEl.reset();
    }
  }

  return (
    <Card>
      <div className="flex items-center justify-between">
        <div>
          <CardTitle>Add a registration</CardTitle>
          <CardDescription>For walk-ins, phone bookings, speakers and guests (complimentary tickets).</CardDescription>
        </div>
        <Button size="sm" variant="secondary" onClick={() => setOpen(!open)}>
          {open ? "Close" : "Add"}
        </Button>
      </div>
      {done && (
        <Alert tone="success" className="mt-3">
          {done.reference} added for {done.attendees[0]?.full_name}
          {done.invoice_number ? `, invoice ${done.invoice_number} issued.` : ", confirmed."}
        </Alert>
      )}
      {open && (
        <form onSubmit={onSubmit} className="mt-4 space-y-3">
          {error && <Alert tone="danger">{error}</Alert>}
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Ticket" htmlFor="sr-ticket">
              <Select id="sr-ticket" name="ticket_type_id" required>
                {tickets.map((t) => (
                  <option key={t.id} value={t.id}>
                    {t.name} ({AUDIENCE_LABELS[t.audience]}) · {Number(t.price) === 0 ? "Free" : formatMoney(t.price, t.currency)}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="Type" htmlFor="sr-source">
              <Select id="sr-source" name="source" defaultValue="staff">
                <option value="staff">Staff booking</option>
                <option value="walk_in">Walk-in at the venue</option>
              </Select>
            </Field>
            <Field label="Attendee name" htmlFor="sr-name">
              <Input id="sr-name" name="full_name" required minLength={2} />
            </Field>
            <Field label="Attendee email" htmlFor="sr-email" hint="Needed for member prices.">
              <Input id="sr-email" name="email" type="email" />
            </Field>
            <Field label="Phone" htmlFor="sr-phone">
              <Input id="sr-phone" name="phone" />
            </Field>
            <Field label="Organisation" htmlFor="sr-org">
              <Input id="sr-org" name="organisation" />
            </Field>
            <Field label="IIA membership number" htmlFor="sr-ref">
              <Input id="sr-ref" name="membership_ref" />
            </Field>
            <Field label="Note" htmlFor="sr-notes">
              <Input id="sr-notes" name="notes" placeholder="e.g. Keynote speaker" />
            </Field>
            <Field label="Booked by (if someone else)" htmlFor="sr-booker">
              <Input id="sr-booker" name="booker_name" />
            </Field>
            <Field label="Booker email" htmlFor="sr-booker-email" hint="Confirmation and any invoice go here.">
              <Input id="sr-booker-email" name="booker_email" type="email" />
            </Field>
          </div>
          <Button type="submit" size="sm" disabled={pending}>
            {pending ? "Saving…" : "Add registration"}
          </Button>
        </form>
      )}
    </Card>
  );
}
