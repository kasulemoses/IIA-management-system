"use client";

import { useState, type FormEvent } from "react";

import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import { Field, Input, Select, Textarea } from "@/components/ui/field";
import { apiFetch } from "@/lib/api/client";
import type { Organisation } from "@/lib/api/types";

import { useMutation } from "../use-mutation";

const MONTHS = [
  "January", "February", "March", "April", "May", "June",
  "July", "August", "September", "October", "November", "December",
];

export function SettingsForm({ org }: { org: Organisation }) {
  const { run, pending, error } = useMutation();
  const [saved, setSaved] = useState(false);

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const f = new FormData(event.currentTarget);
    const text = (k: string) => String(f.get(k) ?? "").trim();
    const optional = (k: string) => text(k) || null;
    setSaved(false);
    const ok = await run(async () => {
      await apiFetch("/settings/organisation", {
        method: "PATCH",
        json: {
          legal_name: text("legal_name"),
          short_name: text("short_name"),
          tin: optional("tin"),
          address: text("address"),
          phone: optional("phone"),
          email: optional("email"),
          website: optional("website"),
          membership_year_start_month: Number(f.get("membership_year_start_month")),
          invoice_prefix: text("invoice_prefix").toUpperCase(),
          receipt_prefix: text("receipt_prefix").toUpperCase(),
          invoice_due_days: Number(f.get("invoice_due_days")),
          payment_instructions: text("payment_instructions"),
          invoice_footer: text("invoice_footer"),
          payments_require_second_person: f.get("payments_require_second_person") === "on",
          grace_period_days: Number(f.get("grace_period_days")),
          reactivation_after_years: Number(f.get("reactivation_after_years")),
          renewal_reminder_days: String(f.get("renewal_reminder_days") ?? "")
            .split(",")
            .map((d) => d.trim())
            .filter(Boolean)
            .map(Number),
          letter_signatory_name: text("letter_signatory_name"),
          letter_signatory_title: text("letter_signatory_title"),
          event_reminder_days: String(f.get("event_reminder_days") ?? "")
            .split(",")
            .map((d) => d.trim())
            .filter(Boolean)
            .map(Number),
          event_payment_reminder_every_days: Number(f.get("event_payment_reminder_every_days")),
          birthday_greetings: f.get("birthday_greetings") === "on",
          daily_jobs_hour: Number(f.get("daily_jobs_hour")),
          cpd_annual_target_hours: Number(f.get("cpd_annual_target_hours")),
          cpd_reminder_month: Number(f.get("cpd_reminder_month")),
        },
      });
      return true;
    });
    if (ok) setSaved(true);
  }

  return (
    <form onSubmit={onSubmit} className="max-w-3xl space-y-6">
      {error && <Alert tone="danger">{error}</Alert>}
      {saved && <Alert tone="success">Settings saved.</Alert>}
      <Card>
        <CardTitle>Organisation</CardTitle>
        <div className="mt-4 grid gap-4 sm:grid-cols-2">
          <Field label="Legal name" htmlFor="legal_name">
            <Input id="legal_name" name="legal_name" defaultValue={org.legal_name} required />
          </Field>
          <Field label="Short name" htmlFor="short_name">
            <Input id="short_name" name="short_name" defaultValue={org.short_name} required />
          </Field>
          <Field label="TIN" htmlFor="tin" hint="Printed on invoices and receipts.">
            <Input id="tin" name="tin" defaultValue={org.tin ?? ""} />
          </Field>
          <Field label="Phone" htmlFor="phone">
            <Input id="phone" name="phone" defaultValue={org.phone ?? ""} />
          </Field>
          <Field label="Email" htmlFor="email">
            <Input id="email" name="email" type="email" defaultValue={org.email ?? ""} />
          </Field>
          <Field label="Website" htmlFor="website">
            <Input id="website" name="website" defaultValue={org.website ?? ""} />
          </Field>
          <div className="sm:col-span-2">
            <Field label="Postal / physical address" htmlFor="address">
              <Textarea id="address" name="address" defaultValue={org.address} />
            </Field>
          </div>
        </div>
      </Card>

      <Card>
        <CardTitle>Billing</CardTitle>
        <div className="mt-4 grid gap-4 sm:grid-cols-2">
          <Field label="Membership year starts in" htmlFor="membership_year_start_month">
            <Select id="membership_year_start_month" name="membership_year_start_month" defaultValue={org.membership_year_start_month}>
              {MONTHS.map((m, i) => (
                <option key={m} value={i + 1}>
                  {m}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Invoices due after (days)" htmlFor="invoice_due_days">
            <Input id="invoice_due_days" name="invoice_due_days" type="number" min="0" max="365" defaultValue={org.invoice_due_days} />
          </Field>
          <Field label="Invoice number prefix" htmlFor="invoice_prefix" hint={`e.g. ${org.invoice_prefix}-2026-000001`}>
            <Input id="invoice_prefix" name="invoice_prefix" defaultValue={org.invoice_prefix} pattern="[A-Za-z0-9]+" required />
          </Field>
          <Field label="Receipt number prefix" htmlFor="receipt_prefix" hint={`e.g. ${org.receipt_prefix}-2026-000001`}>
            <Input id="receipt_prefix" name="receipt_prefix" defaultValue={org.receipt_prefix} pattern="[A-Za-z0-9]+" required />
          </Field>
          <div className="sm:col-span-2">
            <Field label="How to pay (printed on every invoice)" htmlFor="payment_instructions" hint="Bank account, MTN / Airtel merchant codes…">
              <Textarea id="payment_instructions" name="payment_instructions" defaultValue={org.payment_instructions} />
            </Field>
          </div>
          <div className="sm:col-span-2">
            <Field label="Invoice footer" htmlFor="invoice_footer">
              <Textarea id="invoice_footer" name="invoice_footer" defaultValue={org.invoice_footer} className="min-h-14" />
            </Field>
          </div>
          <label className="flex items-start gap-2 text-sm sm:col-span-2">
            <input
              type="checkbox"
              name="payments_require_second_person"
              defaultChecked={org.payments_require_second_person}
              className="mt-1"
            />
            <span>
              A different person must confirm a payment that someone recorded by hand
              <span className="block text-xs text-fg-muted">
                Recommended. Payments matched from a bank or mobile-money statement are already verified.
              </span>
            </span>
          </label>
        </div>
      </Card>
      <Card>
        <CardTitle>Membership standing</CardTitle>
        <div className="mt-4 grid gap-4 sm:grid-cols-2">
          <Field
            label="Grace period after the year ends (days)"
            htmlFor="grace_period_days"
            hint="Members stay in good standing this long after their paid year ends."
          >
            <Input id="grace_period_days" name="grace_period_days" type="number" min="0" max="365" defaultValue={org.grace_period_days} />
          </Field>
          <Field
            label="Reactivation fee applies after (years)"
            htmlFor="reactivation_after_years"
            hint="Lapsed longer than this: the renewal invoice adds the reactivation fee."
          >
            <Input id="reactivation_after_years" name="reactivation_after_years" type="number" min="1" max="10" defaultValue={org.reactivation_after_years} />
          </Field>
          <div className="sm:col-span-2">
            <Field
              label="Renewal reminders (days before the year ends)"
              htmlFor="renewal_reminder_days"
              hint="Comma-separated. Use 0 for the last day and negative numbers for days after it, e.g. 60, 30, 14, 7, 0, -30."
            >
              <Input id="renewal_reminder_days" name="renewal_reminder_days" defaultValue={org.renewal_reminder_days.join(", ")} />
            </Field>
          </div>
        </div>
      </Card>
      <Card>
        <CardTitle>Letters and certificates</CardTitle>
        <p className="mt-1 text-sm text-fg-muted">Who signs letters of good standing and certificates of attendance.</p>
        <div className="mt-4 grid gap-4 sm:grid-cols-2">
          <Field label="Signed by (name)" htmlFor="letter_signatory_name">
            <Input id="letter_signatory_name" name="letter_signatory_name" defaultValue={org.letter_signatory_name} />
          </Field>
          <Field label="Their title" htmlFor="letter_signatory_title">
            <Input id="letter_signatory_title" name="letter_signatory_title" defaultValue={org.letter_signatory_title} />
          </Field>
        </div>
      </Card>
      <Card>
        <CardTitle>Reminders and greetings</CardTitle>
        <p className="mt-1 text-sm text-fg-muted">
          Sent automatically once a day. The wording is under Messages → Message wording.
        </p>
        <div className="mt-4 grid gap-4 sm:grid-cols-2">
          <Field
            label="Event reminders (days before the event)"
            htmlFor="event_reminder_days"
            hint="Comma-separated, e.g. 7, 1. Sent to confirmed attendees with their ticket link."
          >
            <Input id="event_reminder_days" name="event_reminder_days" defaultValue={org.event_reminder_days.join(", ")} />
          </Field>
          <Field
            label="Remind unpaid bookings every (days)"
            htmlFor="event_payment_reminder_every_days"
            hint="Bookings waiting for payment. 0 turns these reminders off."
          >
            <Input
              id="event_payment_reminder_every_days"
              name="event_payment_reminder_every_days"
              type="number"
              min="0"
              max="60"
              defaultValue={org.event_payment_reminder_every_days}
            />
          </Field>
          <Field label="Send at (Kampala time)" htmlFor="daily_jobs_hour" hint="Reminders go out from this hour each day.">
            <Select id="daily_jobs_hour" name="daily_jobs_hour" defaultValue={org.daily_jobs_hour}>
              {Array.from({ length: 24 }, (_, h) => (
                <option key={h} value={h}>
                  {String(h).padStart(2, "0")}:00
                </option>
              ))}
            </Select>
          </Field>
          <label className="flex items-center gap-2 self-end pb-2 text-sm">
            <input type="checkbox" name="birthday_greetings" defaultChecked={org.birthday_greetings} className="size-4" />
            Send members a birthday greeting
          </label>
        </div>
      </Card>
      <Card>
        <CardTitle>CPD</CardTitle>
        <p className="mt-1 text-sm text-fg-muted">
          Hours of continuing professional development each member should earn per calendar year. IIA Uganda events
          count automatically; members add other learning in the portal.
        </p>
        <div className="mt-4 grid gap-4 sm:grid-cols-2">
          <Field label="Yearly target (hours)" htmlFor="cpd_annual_target_hours" hint="0 means no target yet: hours are recorded but nobody is reminded.">
            <Input
              id="cpd_annual_target_hours"
              name="cpd_annual_target_hours"
              type="number"
              min="0"
              max="500"
              defaultValue={org.cpd_annual_target_hours}
            />
          </Field>
          <Field
            label="Remind members who are behind from"
            htmlFor="cpd_reminder_month"
            hint="One email a year to members in good standing below the target."
          >
            <Select id="cpd_reminder_month" name="cpd_reminder_month" defaultValue={org.cpd_reminder_month}>
              <option value={0}>Never</option>
              {Array.from({ length: 12 }, (_, i) => (
                <option key={i + 1} value={i + 1}>
                  {new Date(2000, i, 1).toLocaleString("en-GB", { month: "long" })}
                </option>
              ))}
            </Select>
          </Field>
        </div>
      </Card>
      <Button type="submit" disabled={pending}>
        {pending ? "Saving…" : "Save settings"}
      </Button>
    </form>
  );
}
