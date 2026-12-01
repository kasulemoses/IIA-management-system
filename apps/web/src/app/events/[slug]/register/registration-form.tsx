"use client";

import Link from "next/link";
import { useState, type FormEvent } from "react";

import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardDescription, CardTitle } from "@/components/ui/card";
import { Field, Input, Select, Textarea } from "@/components/ui/field";
import { apiFetch } from "@/lib/api/client";
import type { BookingConfirmation, PublicEvent } from "@/lib/api/types";
import { errorMessage } from "@/lib/errors";
import { AUDIENCE_LABELS } from "@/lib/events";
import { formatMoney } from "@/lib/money";

interface AttendeeState {
  key: number;
  ticket_type_id: string;
  full_name: string;
  email: string;
  phone: string;
  organisation: string;
  job_title: string;
  membership_ref: string;
  certificate_name: string;
  attendance_mode: string;
  dietary_needs: string;
  accessibility_needs: string;
  memberCheck: { eligible: boolean; message: string } | null;
}

let nextKey = 1;

function blank(ticket: string): AttendeeState {
  return {
    key: nextKey++,
    ticket_type_id: ticket,
    full_name: "",
    email: "",
    phone: "",
    organisation: "",
    job_title: "",
    membership_ref: "",
    certificate_name: "",
    attendance_mode: "in_person",
    dietary_needs: "",
    accessibility_needs: "",
    memberCheck: null,
  };
}

export function RegistrationForm({ event }: { event: PublicEvent }) {
  const available = event.tickets.filter((t) => !t.sold_out);
  const byId = new Map(event.tickets.map((t) => [t.id, t]));
  const [attendees, setAttendees] = useState<AttendeeState[]>([blank(available[0]?.id ?? "")]);
  const [billOrg, setBillOrg] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);
  const [done, setDone] = useState<BookingConfirmation | null>(null);

  const update = (key: number, patch: Partial<AttendeeState>) =>
    setAttendees((as) => as.map((a) => (a.key === key ? { ...a, ...patch } : a)));
  const total = attendees.reduce((s, a) => s + Number(byId.get(a.ticket_type_id)?.price ?? 0), 0);
  const currency = event.tickets[0]?.currency ?? "UGX";
  const hybrid = event.mode === "hybrid";

  async function checkMember(a: AttendeeState) {
    try {
      const result = await apiFetch<{ eligible: boolean; message: string }>(`/public/events/${event.slug}/member-check`, {
        method: "POST",
        json: { email: a.email || null, membership_ref: a.membership_ref || null },
      });
      update(a.key, { memberCheck: result });
    } catch (err) {
      update(a.key, { memberCheck: { eligible: false, message: errorMessage(err) } });
    }
  }

  async function onSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const text = (k: string) => String(f.get(k) ?? "").trim() || null;
    setPending(true);
    setError(null);
    try {
      const result = await apiFetch<BookingConfirmation>(`/public/events/${event.slug}/registrations`, {
        method: "POST",
        json: {
          booker_name: text("booker_name"),
          booker_email: text("booker_email"),
          booker_phone: text("booker_phone"),
          bill_to_name: billOrg ? text("bill_to_name") : null,
          bill_to_email: billOrg ? text("bill_to_email") : null,
          bill_to_tin: billOrg ? text("bill_to_tin") : null,
          bill_to_address: billOrg ? text("bill_to_address") : null,
          purchase_order: billOrg ? text("purchase_order") : null,
          attendees: attendees.map((a) => ({
            ticket_type_id: a.ticket_type_id,
            full_name: a.full_name.trim(),
            email: a.email.trim() || null,
            phone: a.phone.trim() || null,
            organisation: a.organisation.trim() || null,
            job_title: a.job_title.trim() || null,
            membership_ref: a.membership_ref.trim() || null,
            certificate_name: a.certificate_name.trim() || null,
            attendance_mode: hybrid ? a.attendance_mode : event.mode === "online" ? "online" : "in_person",
            dietary_needs: a.dietary_needs.trim() || null,
            accessibility_needs: a.accessibility_needs.trim() || null,
          })),
        },
      });
      setDone(result);
      window.scrollTo({ top: 0, behavior: "smooth" });
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setPending(false);
    }
  }

  if (done) {
    const paid = done.status === "confirmed";
    return (
      <Card className="space-y-5">
        <Alert tone="success" title={paid ? "You're registered" : "Your place is reserved"}>
          Reference <strong>{done.reference}</strong>. A confirmation has been emailed.
        </Alert>
        {!paid && done.invoice_number && (
          <div className="space-y-2 rounded-lg border border-brand-200 bg-brand-50 p-4 text-sm">
            <p>
              Invoice <strong>{done.invoice_number}</strong> for{" "}
              <strong>{formatMoney(done.invoice_balance ?? done.total, done.currency)}</strong> has been emailed. Your
              registration is confirmed once payment is received.
            </p>
            {done.payment_instructions && <p className="whitespace-pre-line text-fg-muted">{done.payment_instructions}</p>}
            <p className="text-fg-muted">Please quote {done.invoice_number} as your payment reference.</p>
          </div>
        )}
        <div>
          <p className="mb-2 text-sm font-medium">Attendees</p>
          <ul className="space-y-1 text-sm">
            {done.attendees.map((a) => (
              <li key={a.id} className="flex justify-between gap-3">
                <span>
                  {a.full_name} <span className="text-fg-muted">· {a.ticket_type}</span>
                </span>
                <span className="font-mono text-xs text-fg-muted">{a.ticket_code}</span>
              </li>
            ))}
          </ul>
        </div>
        <Link href={`/events/${done.event_slug}`} className="text-sm text-brand-700 hover:underline">
          Back to the event
        </Link>
      </Card>
    );
  }

  return (
    <form onSubmit={onSubmit} className="space-y-6">
      {error && <Alert tone="danger">{error}</Alert>}

      <Card>
        <CardTitle>Your details</CardTitle>
        <CardDescription>The confirmation and invoice are sent to this email.</CardDescription>
        <div className="mt-4 grid gap-4 sm:grid-cols-2">
          <Field label="Full name" htmlFor="booker_name">
            <Input id="booker_name" name="booker_name" required minLength={2} autoComplete="name" />
          </Field>
          <Field label="Email" htmlFor="booker_email">
            <Input id="booker_email" name="booker_email" type="email" required autoComplete="email" />
          </Field>
          <Field label="Phone" htmlFor="booker_phone">
            <Input id="booker_phone" name="booker_phone" autoComplete="tel" />
          </Field>
        </div>
        <label className="mt-4 flex items-center gap-2 text-sm">
          <input type="checkbox" checked={billOrg} onChange={(e) => setBillOrg(e.target.checked)} /> Invoice my
          organisation (employer pays / LPO)
        </label>
        {billOrg && (
          <div className="mt-4 grid gap-4 sm:grid-cols-2">
            <Field label="Organisation name" htmlFor="bill_to_name">
              <Input id="bill_to_name" name="bill_to_name" required />
            </Field>
            <Field label="Accounts email" htmlFor="bill_to_email">
              <Input id="bill_to_email" name="bill_to_email" type="email" />
            </Field>
            <Field label="TIN" htmlFor="bill_to_tin">
              <Input id="bill_to_tin" name="bill_to_tin" />
            </Field>
            <Field label="LPO / purchase order no." htmlFor="purchase_order">
              <Input id="purchase_order" name="purchase_order" />
            </Field>
            <div className="sm:col-span-2">
              <Field label="Address" htmlFor="bill_to_address">
                <Textarea id="bill_to_address" name="bill_to_address" className="min-h-14" />
              </Field>
            </div>
          </div>
        )}
      </Card>

      {attendees.map((a, index) => {
        const ticket = byId.get(a.ticket_type_id);
        const isMemberTicket = ticket?.audience === "member";
        return (
          <Card key={a.key}>
            <div className="flex items-center justify-between">
              <CardTitle>Attendee {index + 1}</CardTitle>
              {attendees.length > 1 && (
                <Button variant="ghost" size="sm" onClick={() => setAttendees((as) => as.filter((x) => x.key !== a.key))}>
                  Remove
                </Button>
              )}
            </div>
            <div className="mt-4 grid gap-4 sm:grid-cols-2">
              <div className="sm:col-span-2">
                <Field label="Ticket" htmlFor={`ticket-${a.key}`}>
                  <Select
                    id={`ticket-${a.key}`}
                    value={a.ticket_type_id}
                    onChange={(e) => update(a.key, { ticket_type_id: e.target.value, memberCheck: null })}
                  >
                    {available.map((t) => (
                      <option key={t.id} value={t.id}>
                        {t.name} ({AUDIENCE_LABELS[t.audience]}) · {Number(t.price) === 0 ? "Free" : formatMoney(t.price, t.currency)}
                      </option>
                    ))}
                  </Select>
                </Field>
              </div>
              <Field label="Full name" htmlFor={`name-${a.key}`}>
                <Input id={`name-${a.key}`} required minLength={2} value={a.full_name} onChange={(e) => update(a.key, { full_name: e.target.value })} />
              </Field>
              <Field label="Email" htmlFor={`email-${a.key}`} hint="Their ticket is sent here.">
                <Input
                  id={`email-${a.key}`}
                  type="email"
                  required={index === 0 || isMemberTicket}
                  value={a.email}
                  onChange={(e) => update(a.key, { email: e.target.value, memberCheck: null })}
                />
              </Field>
              {isMemberTicket && (
                <div className="space-y-2 rounded-lg border border-brand-200 bg-brand-50 p-3 sm:col-span-2">
                  <p className="text-sm">
                    Member price: we check that this person is an IIA Uganda member in good standing, using their email
                    above or their IIA membership number.
                  </p>
                  <div className="flex flex-wrap items-end gap-2">
                    <div className="w-full sm:w-64">
                      <Field label="IIA membership number (optional)" htmlFor={`ref-${a.key}`}>
                        <Input id={`ref-${a.key}`} value={a.membership_ref} onChange={(e) => update(a.key, { membership_ref: e.target.value, memberCheck: null })} />
                      </Field>
                    </div>
                    <Button variant="secondary" size="sm" onClick={() => checkMember(a)} disabled={!a.email && !a.membership_ref}>
                      Check membership
                    </Button>
                  </div>
                  {a.memberCheck && (
                    <Badge tone={a.memberCheck.eligible ? "success" : "warning"}>{a.memberCheck.message}</Badge>
                  )}
                </div>
              )}
              <Field label="Phone" htmlFor={`phone-${a.key}`}>
                <Input id={`phone-${a.key}`} value={a.phone} onChange={(e) => update(a.key, { phone: e.target.value })} />
              </Field>
              <Field label="Organisation" htmlFor={`org-${a.key}`}>
                <Input id={`org-${a.key}`} value={a.organisation} onChange={(e) => update(a.key, { organisation: e.target.value })} />
              </Field>
              <Field label="Job title" htmlFor={`job-${a.key}`}>
                <Input id={`job-${a.key}`} value={a.job_title} onChange={(e) => update(a.key, { job_title: e.target.value })} />
              </Field>
              <Field label="Name on certificate" htmlFor={`cert-${a.key}`} hint="If different, e.g. with title or initials.">
                <Input id={`cert-${a.key}`} value={a.certificate_name} onChange={(e) => update(a.key, { certificate_name: e.target.value })} />
              </Field>
              {hybrid && (
                <Field label="Attending" htmlFor={`mode-${a.key}`}>
                  <Select id={`mode-${a.key}`} value={a.attendance_mode} onChange={(e) => update(a.key, { attendance_mode: e.target.value })}>
                    <option value="in_person">In person</option>
                    <option value="online">Online</option>
                  </Select>
                </Field>
              )}
              <Field label="Dietary needs" htmlFor={`diet-${a.key}`}>
                <Input id={`diet-${a.key}`} value={a.dietary_needs} onChange={(e) => update(a.key, { dietary_needs: e.target.value })} />
              </Field>
              <Field label="Accessibility needs" htmlFor={`access-${a.key}`}>
                <Input id={`access-${a.key}`} value={a.accessibility_needs} onChange={(e) => update(a.key, { accessibility_needs: e.target.value })} />
              </Field>
            </div>
          </Card>
        );
      })}

      <div className="flex flex-wrap items-center justify-between gap-3">
        <Button variant="secondary" onClick={() => setAttendees((as) => [...as, blank(available[0]?.id ?? "")])}>
          Add another person
        </Button>
        <p className="text-lg font-semibold">Total {total === 0 ? "Free" : formatMoney(total, currency)}</p>
      </div>

      {event.terms && (
        <label className="flex items-start gap-2 text-sm">
          <input type="checkbox" required className="mt-1" /> I accept the event terms shown on the event page.
        </label>
      )}
      <Button type="submit" disabled={pending} className="w-full sm:w-auto">
        {pending ? "Registering…" : total === 0 ? "Register" : "Register and get invoice"}
      </Button>
      {total > 0 && (
        <p className="text-xs text-fg-muted">
          Your place is reserved now and confirmed once the invoice is paid. Contact IIA Uganda for any changes; there are
          no online cancellations or refunds.
        </p>
      )}
    </form>
  );
}
